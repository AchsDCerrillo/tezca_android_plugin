package com.acme.shop.feature.checkout.domain.usecase

import javax.inject.Inject

/** Applies a percentage coupon; coupons over 50 % or on totals under 10.00 are rejected. */
internal class ApplyCouponUseCase @Inject constructor() {
    operator fun invoke(totalCents: Long, percent: Int): Long? {
        if (percent <= 0 || percent > MAX_PERCENT) return null
        if (totalCents < MIN_TOTAL_CENTS) return null
        return totalCents - totalCents * percent / 100
    }

    private companion object {
        const val MAX_PERCENT = 50
        const val MIN_TOTAL_CENTS = 1_000L
    }
}
