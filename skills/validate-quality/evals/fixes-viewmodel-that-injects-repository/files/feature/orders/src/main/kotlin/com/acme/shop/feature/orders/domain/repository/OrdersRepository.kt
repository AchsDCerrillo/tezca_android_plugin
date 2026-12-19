package com.acme.shop.feature.orders.domain.repository

import com.acme.shop.feature.orders.domain.model.Order
import kotlinx.coroutines.flow.Flow

internal interface OrdersRepository {
    fun observeOrders(): Flow<List<Order>>
}
