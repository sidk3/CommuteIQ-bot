"""Check usage locally or explicitly run one metered API smoke test."""

import argparse
import asyncio

import httpx
from sqlalchemy import text

from commute.config import ROUTES, Settings
from commute.database import database
from commute.google_routes import GoogleRoutes
from commute.routing import Trip, Unavailable
from commute.usage import Blocked, Gateway


async def run(live_test: bool) -> None:
    settings = Settings()
    engine = database(settings)
    try:
        async with engine.connect() as connection:
            used = await connection.scalar(
                text("""
                SELECT count(*) FROM api_attempt WHERE operation=:op AND outcome <> 'denied'
                AND user_id=(SELECT id FROM commuter WHERE telegram_id=:owner)
                AND started >= date_trunc('month',now(),'UTC')
            """),
                {"op": ROUTES, "owner": settings.admin_id},
            )
            owner = await connection.scalar(
                text("SELECT id FROM commuter WHERE telegram_id=:owner"),
                {"owner": settings.admin_id},
            )
        budget = settings.budget(ROUTES)
        print(f"{settings.db_name} | Owner attempts this UTC month: {used}")
        print(f"Monthly cap: {budget.month}" if budget else "Live Routes disabled or key missing.")
        if live_test:
            if not owner or not budget or settings.db_name != "commute_dev":
                raise SystemExit("Test requires live mode, commute_dev and a Google Routes key.")
            # Fixed sample inputs in Hyderabad, never personal commute data.
            sample = Trip((17.385, 78.4867), (17.405, 78.475), "Two-wheeler", user_id=owner)
            async with httpx.AsyncClient(trust_env=False) as client:
                routes = await GoogleRoutes(Gateway(settings, engine), client).get_routes(sample)
                print(f"Google Maps responded with {len(routes)} sample route(s).")
                if not routes:
                    raise SystemExit("No ETA available for the sample.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--live-test", action="store_true", help="Spend one request on a sample trip"
    )
    try:
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(run(parser.parse_args().live_test))
    except Blocked:
        raise SystemExit("Route budget unavailable.") from None
    except Unavailable as exc:
        raise SystemExit(str(exc)) from None
    except Exception as exc:
        raise SystemExit(f"Check failed ({type(exc).__name__}).") from None
