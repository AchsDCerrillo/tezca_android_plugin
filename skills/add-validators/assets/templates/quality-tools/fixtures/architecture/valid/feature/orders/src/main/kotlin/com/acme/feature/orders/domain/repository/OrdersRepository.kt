package com.acme.feature.orders.domain.repository

internal interface OrdersRepository {
    fun observeOrders(): Flow<List<Order>>
}
