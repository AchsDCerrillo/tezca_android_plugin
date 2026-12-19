package com.acme.shop.feature.checkout.domain.usecase

import org.junit.Assert.assertNotNull
import org.junit.Test

class ApplyCouponUseCaseTest {
    private val applyCoupon = ApplyCouponUseCase()

    @Test
    fun `applies a coupon`() {
        assertNotNull(applyCoupon(5_000, 10))
    }
}
