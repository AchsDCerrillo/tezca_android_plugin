package com.acme.feature.orders.data.repository

import com.acme.feature.orders.data.remote.OrderDto
import com.acme.feature.orders.domain.repository.OrdersRepository

internal class OrdersRepositoryImpl @Inject constructor() : OrdersRepository {
    override fun observeOrders() = flowOf(emptyList<Order>())
}
