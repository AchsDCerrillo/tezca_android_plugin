package com.acme.feature.orders.domain.usecase

import android.content.Context
import com.acme.feature.orders.data.local.OrdersLocalDataSource

internal class GetOrdersUseCase(private val local: OrdersLocalDataSource) {
    fun execute() = local.orders()
    fun refresh() = Unit
}
