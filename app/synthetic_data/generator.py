import random
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import AuditContext
from app.config import settings
from app.domains.currency_catalog.models import CurrencyDefinition
from app.domains.item_catalog.models import ItemDefinition
from app.domains.player_currency.service import adjust_currency, consume_currency, grant_currency
from app.domains.player_inventory.service import adjust_item, grant_item, remove_item
from app.models import Player

MAX_PLAYERS_PER_RUN = 1_000
DATASET_KEY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")

NICKNAME_PREFIXES = ("Amber", "Brisk", "Calm", "Daring", "Lucky", "Silent", "Swift")
NICKNAME_SUFFIXES = ("Badger", "Comet", "Dragon", "Falcon", "Otter", "Panda", "Wolf")
BAN_REASONS = ("synthetic policy violation", "synthetic repeated abuse", "synthetic bot activity")


@dataclass(frozen=True)
class GenerationReport:
    dataset_key: str
    players: int
    active_items_available: int
    active_currencies_available: int
    inventory_operations: int = 0
    currency_operations: int = 0
    dry_run: bool = False


def ensure_nonproduction_enabled(app_env: str, synthetic_data_enabled: bool) -> None:
    if app_env.casefold() not in {"development", "test"}:
        raise ValueError("Synthetic data generation is permitted only in development or test.")
    if not synthetic_data_enabled:
        raise ValueError("Set SYNTHETIC_DATA_ENABLED=true to explicitly enable generation.")


def validate_dataset_key(dataset_key: str) -> str:
    normalized = dataset_key.strip().casefold()
    if not DATASET_KEY_PATTERN.fullmatch(normalized):
        raise ValueError("dataset-key must be 1-32 lowercase letters, digits, '_' or '-'.")
    return normalized


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("as-of must include a timezone, for example 2026-12-15T00:00:00Z.")
    return value.astimezone(timezone.utc)


def _event_times(
    rng: random.Random, registered_at: datetime, as_of: datetime, count: int
) -> list[datetime]:
    if count <= 0:
        return []
    start = registered_at + timedelta(seconds=1)
    span_seconds = max(1, int((as_of - start).total_seconds()))
    if span_seconds >= count:
        offsets = sorted(rng.sample(range(span_seconds + 1), count))
    else:
        offsets = list(range(count))
    return [start + timedelta(seconds=offset) for offset in offsets]


def _operation_id(namespace: UUID, *parts: object) -> UUID:
    return uuid5(namespace, ":".join(str(part) for part in parts))


def _player_profile(rng: random.Random, index: int, dataset_key: str, as_of: datetime):
    player_id = _operation_id(uuid5(NAMESPACE_URL, f"game-platform:{dataset_key}"), "player", index)
    registered_at = as_of - timedelta(
        days=rng.randint(1, 180),
        hours=rng.randint(0, 23),
        minutes=rng.randint(0, 59),
    )
    if registered_at >= as_of:
        registered_at = as_of - timedelta(seconds=2)

    status = rng.choices(["active", "suspended", "banned"], weights=[70, 15, 15], k=1)[0]
    last_login_at = None
    if rng.random() < (0.9 if status == "active" else 0.65):
        activity_age_days = rng.choices([0, 1, 7, 30, 90], weights=[35, 20, 20, 15, 10], k=1)[0]
        last_login_at = as_of - timedelta(
            days=activity_age_days, hours=rng.randint(0, 23), minutes=rng.randint(0, 59)
        )
        last_login_at = max(registered_at, last_login_at)

    banned_at = None
    ban_reason = None
    if status == "banned":
        available_seconds = max(1, int((as_of - registered_at).total_seconds()))
        minimum_ban_age = min(86_400, available_seconds)
        banned_at = registered_at + timedelta(
            seconds=rng.randint(minimum_ban_age, available_seconds)
        )
        ban_reason = rng.choice(BAN_REASONS)
        if last_login_at is not None and last_login_at > banned_at:
            last_login_at = banned_at

    code = f"synthetic-{dataset_key}-{index:06d}"
    email = f"{player_id.hex}@synthetic.example.test" if rng.random() < 0.75 else None
    nickname = f"{rng.choice(NICKNAME_PREFIXES)}{rng.choice(NICKNAME_SUFFIXES)}{index:04d}"
    level = rng.choices([1, 2, 3, 5, 10, 20, 35, 50], weights=[22, 18, 16, 15, 12, 8, 5, 4], k=1)[0]
    player = Player(
        id=player_id,
        player_code=code,
        email=email,
        nickname=nickname,
        level=level,
        status="active",  # Asset services require active players while history is generated.
        registered_at=registered_at,
        last_login_at=last_login_at,
    )
    return player, status, banned_at, ban_reason


def _audit_context(namespace: UUID, operation_id: UUID) -> AuditContext:
    return AuditContext(
        actor_type="system",
        request_id=_operation_id(namespace, "audit-request", operation_id),
    )


def _weighted_sample(rng: random.Random, values: list, count: int) -> list:
    """Select without replacement, favoring earlier stable catalog codes."""
    pool = list(values)
    selected = []
    while pool and len(selected) < count:
        weights = [1 / ((index + 1) ** 1.2) for index in range(len(pool))]
        chosen = rng.choices(pool, weights=weights, k=1)[0]
        selected.append(chosen)
        pool.remove(chosen)
    return selected


def generate_dataset(
    db: Session,
    *,
    players_count: int,
    seed: int,
    dataset_key: str,
    as_of: datetime,
    dry_run: bool = False,
) -> GenerationReport:
    """Stage one deterministic synthetic dataset in the caller's transaction."""
    ensure_nonproduction_enabled(settings.app_env, settings.synthetic_data_enabled)
    dataset_key = validate_dataset_key(dataset_key)
    as_of = _aware_utc(as_of)
    if not 1 <= players_count <= MAX_PLAYERS_PER_RUN:
        raise ValueError(f"players must be between 1 and {MAX_PLAYERS_PER_RUN}.")

    items = list(
        db.scalars(
            select(ItemDefinition)
            .where(ItemDefinition.is_active.is_(True))
            .order_by(ItemDefinition.code)
        )
    )
    currencies = list(
        db.scalars(
            select(CurrencyDefinition)
            .where(CurrencyDefinition.is_active.is_(True))
            .order_by(CurrencyDefinition.code)
        )
    )
    if not items:
        raise ValueError("Create at least one active Item Definition before generating data.")
    if not currencies:
        raise ValueError("Create at least one active Currency Definition before generating data.")

    player_code_prefix = f"synthetic-{dataset_key}-"
    existing = db.scalar(
        select(Player.id)
        .where(Player.player_code.startswith(player_code_prefix, autoescape=True))
        .limit(1)
    )
    if existing is not None:
        raise ValueError(
            f"Dataset '{dataset_key}' already exists. Use a new dataset-key; existing data is immutable."
        )

    report = GenerationReport(
        dataset_key=dataset_key,
        players=players_count,
        active_items_available=len(items),
        active_currencies_available=len(currencies),
        dry_run=dry_run,
    )
    if dry_run:
        return report

    rng = random.Random(seed)
    namespace = uuid5(NAMESPACE_URL, f"game-platform:{dataset_key}")
    profiles = [
        _player_profile(rng, index, dataset_key, as_of) for index in range(1, players_count + 1)
    ]
    db.add_all(profile[0] for profile in profiles)
    db.flush()

    inventory_operations = 0
    currency_operations = 0
    for index, (player, _, _, _) in enumerate(profiles, start=1):
        # Popularity is skewed toward the first few catalog codes, as in a small game catalog.
        item_count = rng.choices([0, 1, 2, 3, 4], weights=[12, 38, 27, 16, 7], k=1)[0]
        item_count = min(item_count, len(items))
        selected_items = _weighted_sample(rng, items, item_count)
        for item in selected_items:
            quantity = (
                1
                if not item.is_stackable
                else rng.choices([1, 2, 5, 10, 25, 100], weights=[20, 22, 22, 18, 13, 5], k=1)[0]
            )
            operations: list[tuple[str, int]] = [("grant", quantity)]
            if rng.random() < 0.55:
                action = rng.choices(["grant", "remove", "adjust"], weights=[45, 30, 25], k=1)[0]
                current = quantity
                if action == "grant":
                    delta = 1 if not item.is_stackable else rng.randint(1, min(item.max_stack, 50))
                    operations.append(("grant", delta))
                elif action == "remove":
                    operations.append(("remove", rng.randint(1, current)))
                else:
                    delta = rng.randint(1, min(item.max_stack, 10))
                    operations.append(("adjust", delta))

            timeline_end = profiles[index - 1][2] or as_of
            event_times = _event_times(rng, player.registered_at, timeline_end, len(operations))
            for op_index, ((action, amount), occurred_at) in enumerate(
                zip(operations, event_times, strict=True), start=1
            ):
                operation_id = _operation_id(namespace, "inventory", player.id, item.id, op_index)
                reason = f"synthetic:{dataset_key}: {action}"
                audit = _audit_context(namespace, operation_id)
                if action == "grant":
                    grant_item(
                        db,
                        player.id,
                        item.id,
                        operation_id=operation_id,
                        quantity=amount,
                        reason=reason,
                        audit=audit,
                        occurred_at=occurred_at,
                        generation_namespace=namespace,
                    )
                elif action == "remove":
                    remove_item(
                        db,
                        player.id,
                        item.id,
                        operation_id=operation_id,
                        quantity=amount,
                        reason=reason,
                        audit=audit,
                        occurred_at=occurred_at,
                        generation_namespace=namespace,
                    )
                else:
                    adjust_item(
                        db,
                        player.id,
                        item.id,
                        operation_id=operation_id,
                        quantity_delta=amount,
                        reason=reason,
                        audit=audit,
                        occurred_at=occurred_at,
                        generation_namespace=namespace,
                    )
                inventory_operations += 1

        currency_count = min(rng.choices([1, 2, 3], weights=[55, 32, 13], k=1)[0], len(currencies))
        selected_currencies = _weighted_sample(rng, currencies, currency_count)
        for currency in selected_currencies:
            starting_amount = rng.choices(
                [100, 500, 1_000, 5_000, 10_000], weights=[15, 25, 30, 20, 10], k=1
            )[0]
            operations = [("grant", starting_amount)]
            if rng.random() < 0.65:
                action = rng.choices(["consume", "adjust"], weights=[70, 30], k=1)[0]
                if action == "consume":
                    operations.append((action, rng.randint(1, starting_amount)))
                else:
                    operations.append((action, rng.randint(1, min(100, starting_amount))))
            timeline_end = profiles[index - 1][2] or as_of
            event_times = _event_times(rng, player.registered_at, timeline_end, len(operations))
            for op_index, ((action, amount), occurred_at) in enumerate(
                zip(operations, event_times, strict=True), start=1
            ):
                operation_id = _operation_id(
                    namespace, "currency", player.id, currency.id, op_index
                )
                reason = f"synthetic:{dataset_key}: {action}"
                audit = _audit_context(namespace, operation_id)
                if action == "grant":
                    grant_currency(
                        db,
                        player.id,
                        currency.id,
                        operation_id=operation_id,
                        amount=amount,
                        reason=reason,
                        audit=audit,
                        occurred_at=occurred_at,
                        generation_namespace=namespace,
                    )
                elif action == "consume":
                    consume_currency(
                        db,
                        player.id,
                        currency.id,
                        operation_id=operation_id,
                        amount=amount,
                        reason=reason,
                        audit=audit,
                        occurred_at=occurred_at,
                        generation_namespace=namespace,
                    )
                else:
                    adjust_currency(
                        db,
                        player.id,
                        currency.id,
                        operation_id=operation_id,
                        amount_delta=amount,
                        reason=reason,
                        audit=audit,
                        occurred_at=occurred_at,
                        generation_namespace=namespace,
                    )
                currency_operations += 1

        _, final_status, banned_at, ban_reason = profiles[index - 1]
        player.status = final_status
        player.banned_at = banned_at
        player.ban_reason = ban_reason

    return GenerationReport(
        dataset_key=dataset_key,
        players=players_count,
        active_items_available=len(items),
        active_currencies_available=len(currencies),
        inventory_operations=inventory_operations,
        currency_operations=currency_operations,
    )
