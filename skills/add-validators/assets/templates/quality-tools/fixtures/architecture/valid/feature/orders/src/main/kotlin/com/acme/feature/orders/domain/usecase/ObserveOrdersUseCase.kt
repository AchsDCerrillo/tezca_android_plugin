package com.acme.feature.orders.domain.usecase

import com.acme.feature.orders.domain.model.Order
import com.acme.feature.orders.domain.repository.OrdersRepository
import kotlinx.coroutines.flow.Flow

internal class ObserveOrdersUseCase @Inject constructor(private val repository: OrdersRepository) {
    operator fun invoke(): Flow<List<Order>> = repository.observeOrders()
}
