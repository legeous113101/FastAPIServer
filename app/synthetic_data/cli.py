import argparse
from datetime import datetime, timezone

from app.config import settings
from app.database import SessionLocal
from app.synthetic_data.generator import (
    GenerationReport,
    ensure_nonproduction_enabled,
    generate_dataset,
)


def _parse_as_of(value: str) -> datetime:
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("as-of must be an ISO 8601 datetime.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise argparse.ArgumentTypeError(
            "as-of must include a timezone, e.g. 2026-12-15T00:00:00Z."
        )
    return parsed.astimezone(timezone.utc)


def _format_report(report: GenerationReport) -> str:
    if report.dry_run:
        return (
            f"Dry run: dataset={report.dataset_key}, players={report.players}, "
            f"active_items={report.active_items_available}, "
            f"active_currencies={report.active_currencies_available}. No rows written."
        )
    return (
        f"Generated dataset={report.dataset_key}: players={report.players}, "
        f"inventory_operations={report.inventory_operations}, "
        f"currency_operations={report.currency_operations}."
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic game data in dev/test only.")
    parser.add_argument("--players", type=int, default=100, help="Players to generate (1-1000).")
    parser.add_argument("--seed", type=int, required=True, help="Fixed random seed.")
    parser.add_argument(
        "--dataset-key", required=True, help="Unique reusable dataset label (1-32 safe chars)."
    )
    parser.add_argument(
        "--as-of",
        type=_parse_as_of,
        default=datetime.now(timezone.utc),
        help="UTC reference date for player activity and transaction history.",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Validate inputs without writing rows."
    )
    args = parser.parse_args(argv)

    try:
        # This check deliberately precedes any database connection or query.
        ensure_nonproduction_enabled(settings.app_env, settings.synthetic_data_enabled)
        with SessionLocal.begin() as db:
            report = generate_dataset(
                db,
                players_count=args.players,
                seed=args.seed,
                dataset_key=args.dataset_key,
                as_of=args.as_of,
                dry_run=args.dry_run,
            )
    except ValueError as exc:
        parser.error(str(exc))
    print(_format_report(report))


if __name__ == "__main__":
    main()
