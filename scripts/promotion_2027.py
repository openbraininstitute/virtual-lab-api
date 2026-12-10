"""Extend the 50% subscription promotion until 31 Dec 2027. Run it once.

Rule: only invoices dated on or before 31 Dec 2027 get the discount, and it
stops by itself (no cleanup run needed).

    1. creates the 2027 coupons (skips the ones that already exist and match):
       - yearly_promotion_2027: once
       - monthly_promotion_2027_<n>m, n = 1..13: repeating n months
         A Stripe discount can't end on a date, only after n months. So the app
         gives a monthly sign-up the coupon for the months left until Dec 2027
         (services/billing.subscription_coupon_id, DISCOUNT_END_AT).
    2. moves every current promotion user onto them, same rule:
       - monthly: run by 20 Dec 2026 -> 13 months: Dec 2026..Dec 2027 invoices
       - yearly:  the once coupon, used on their 2027 renewal

New users get the coupons through DISCOUNT_MONTHLY_ID (prefix),
DISCOUNT_YEARLY_ID and DISCOUNT_END_AT (AWS: virtual-lab-manager/container.tf).
Nothing is stored in the database.

Dry-run by default: it reads Stripe and prints the plan. `--apply` writes.
Safe to run again: done items are skipped (idempotent).

    uv run python scripts/promotion_2027.py --env-file .env.production
    uv run python scripts/promotion_2027.py --env-file .env.production --apply
"""

import argparse
import calendar
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

import stripe
from dotenv import dotenv_values
from loguru import logger

logger.configure(handlers=[{"sink": sys.stdout, "format": "{message}"}])

Interval = Literal["month", "year"]


@dataclass(frozen=True)
class Coupon:
    id: str
    name: str
    duration: Literal["once", "repeating"]
    months: int | None = None


# Campaign data: next promotion = change these values, not the code.
PERCENT_OFF = 50
REDEEM_BY = datetime(
    2027, 12, 31, 23, 59, 59, tzinfo=timezone.utc
)  # = app DISCOUNT_END_AT
OLD_COUPONS = {"monthly_promotion_2nd_year", "yearly_promotion_2nd_year"}
MONTHLY_PREFIX = "monthly_promotion_2027"  # = app DISCOUNT_MONTHLY_ID
YEARLY = Coupon("yearly_promotion_2027", "Yearly promotion 2027", "once")
MAX_MONTHS = (
    13  # a sign-up in Dec 2026; deploy the app change before 2027 for this to hold
)
MONTHLY = {
    n: Coupon(
        f"{MONTHLY_PREFIX}_{n}m", f"Monthly promotion 2027 ({n} months)", "repeating", n
    )
    for n in range(1, MAX_MONTHS + 1)
}
ALL_COUPONS = [YEARLY, *MONTHLY.values()]
LIVE_STATUSES = {"active", "trialing", "past_due"}
STRIPE_API_VERSION = "2024-04-10"  # same as the app (settings.STRIPE_API_VERSION)


def add_months(when: datetime, months: int) -> datetime:
    """Same month arithmetic as Stripe: day clamped to the target month's length."""
    total = when.month - 1 + months
    year, month = when.year + total // 12, total % 12 + 1
    return when.replace(
        year=year, month=month, day=min(when.day, calendar.monthrange(year, month)[1])
    )


def months_left(now: datetime) -> int:
    """Monthly invoices from this month through Dec 2027 (same as the app's rule)."""
    start, last = now.astimezone(timezone.utc), REDEEM_BY
    return (last.year - start.year) * 12 + last.month - start.month + 1


def ts(value: int | None) -> datetime | None:
    return datetime.fromtimestamp(value, timezone.utc) if value else None


def day(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d") if value else "-"


def coupon_id_of(discount) -> str | None:
    return discount.coupon.id if discount and discount.get("coupon") else None


def ensure_coupon(client: stripe.StripeClient, spec: Coupon, apply: bool) -> bool:
    """Create the coupon, or check the existing one matches. False = stop."""
    try:
        found = client.coupons.retrieve(spec.id)
    except stripe.InvalidRequestError as e:
        if e.code != "resource_missing":
            raise
        found = None

    if found is not None:
        wrong = {
            "percent_off": (found.percent_off, PERCENT_OFF),
            "duration": (found.duration, spec.duration),
            "duration_in_months": (found.duration_in_months, spec.months),
            "redeem_by": (ts(found.redeem_by), REDEEM_BY),
        }
        wrong = {k: v for k, v in wrong.items() if v[0] != v[1]}
        if wrong:
            logger.error(
                f"❌ coupon {spec.id} exists but differs (have, want): {wrong}"
            )
            return False
        logger.info(f"✓ coupon {spec.id} already exists")
        return True

    params: stripe.CouponService.CreateParams = {
        "id": spec.id,
        "name": spec.name,
        "percent_off": PERCENT_OFF,
        "duration": spec.duration,
        "redeem_by": int(REDEEM_BY.timestamp()),
    }
    if spec.months:
        params["duration_in_months"] = spec.months
    if apply:
        client.coupons.create(
            params
        )  # fixed id: a second create fails, never duplicates
    logger.info(f"{'✅ created' if apply else '🧪 would create'} coupon {params}")
    return True


def check_window(sub, interval: Interval, months: int, now: datetime) -> str | None:
    """Why this subscription can't get the coupon now, or None if it can."""
    period_end = ts(sub.current_period_end)
    if interval == "year":
        # the once coupon is used on the next renewal: it must be a 2027 invoice
        if period_end > REDEEM_BY:
            return f"next yearly renewal {day(period_end)} is after 2027"
        return None
    # monthly: the discount must cover the Dec 2027 invoice and stop before Jan 2028
    end = add_months(now, months)
    anchor = ts(
        sub.billing_cycle_anchor
    )  # the billing day; period_end may be clamped (e.g. 28 Feb)
    last_2027 = add_months(anchor, (2027 - anchor.year) * 12 + 12 - anchor.month)
    first_2028 = add_months(last_2027, 1)
    if not last_2027 < end < first_2028:
        return (
            f"discount would end {day(end)}; must be after {day(last_2027)} and "
            f"before {day(first_2028)}"
        )
    return None


def iter_live_subscriptions(client: stripe.StripeClient):
    # one paged list call (100 per page) with the latest invoice inlined:
    # no per-subscription request
    params = {"status": "all", "limit": 100, "expand": ["data.latest_invoice"]}
    for sub in client.subscriptions.list(params).auto_paging_iter():
        if sub.status in LIVE_STATUSES:
            yield sub


def start(client: stripe.StripeClient, apply: bool) -> bool:
    if not all([ensure_coupon(client, spec, apply) for spec in ALL_COUPONS]):
        return False

    now = datetime.now(timezone.utc)
    months = months_left(now)
    if not 1 <= months <= MAX_MONTHS:
        logger.error(
            f"❌ {months} months left: outside 1..{MAX_MONTHS}, nothing to move"
        )
        return False
    new_ids = {c.id for c in ALL_COUPONS}
    done = moved = skipped = 0
    for sub in iter_live_subscriptions(client):
        current = coupon_id_of(sub.discount)
        invoice = sub.latest_invoice
        last_paid = coupon_id_of(invoice.discount) if invoice else None
        if current in new_ids:
            done += 1
            continue
        if current not in OLD_COUPONS and last_paid not in OLD_COUPONS:
            continue  # not a promotion user

        interval: Interval = sub["items"].data[0].price.recurring.interval
        target = MONTHLY[months] if interval == "month" else YEARLY
        label = f"{sub.id} ({interval}, customer {sub.customer}, renews {day(ts(sub.current_period_end))})"
        reason = check_window(sub, interval, months, now)
        if reason:
            skipped += 1
            logger.error(f"❌ skip {label}: {reason}")
            continue

        if not apply:
            moved += 1
            logger.info(f"🧪 would set {target.id} on {label}")
            continue
        updated = client.subscriptions.update(
            sub.id,
            {"discounts": [{"coupon": target.id}]},  # replaces the old discount
            {"idempotency_key": f"promotion-2027-{sub.id}-{target.id}"},
        )
        got = coupon_id_of(updated.discount)
        if got != target.id:
            skipped += 1
            logger.error(f"❌ {label}: Stripe shows coupon {got}, expected {target.id}")
            continue
        moved += 1
        logger.info(
            f"✅ set {target.id} on {label}, discount ends {day(ts(updated.discount.end))}"
        )

    verb = "moved" if apply else "to move"
    logger.info(f"\n{verb}: {moved}, already done: {done}, skipped (errors): {skipped}")
    if not apply:
        logger.info("dry-run: nothing written. Add --apply to do it.")
    return skipped == 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--env-file", default=".env.local", help="file with STRIPE_SECRET_KEY"
    )
    parser.add_argument(
        "--apply", action="store_true", help="write to Stripe (default: dry-run)"
    )
    args = parser.parse_args()

    key = (dotenv_values(args.env_file).get("STRIPE_SECRET_KEY") or "").strip('"')
    if not key:
        raise SystemExit(f"STRIPE_SECRET_KEY missing in {args.env_file}")
    mode = "LIVE" if "_live_" in key else "test"
    logger.info(f"Stripe {mode} mode, {'APPLY' if args.apply else 'dry-run'}\n")

    client = stripe.StripeClient(key, stripe_version=STRIPE_API_VERSION)
    ok = start(client, args.apply)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
