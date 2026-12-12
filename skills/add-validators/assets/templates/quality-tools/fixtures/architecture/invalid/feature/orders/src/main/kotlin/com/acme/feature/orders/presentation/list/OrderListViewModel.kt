package com.acme.feature.orders.presentation.list

import android.content.Context
import com.acme.feature.orders.data.remote.OrderDto
import com.acme.feature.orders.domain.repository.OrdersRepository
import kotlinx.coroutines.flow.MutableStateFlow

class OrderListViewModel(
    private val repository: OrdersRepository,
    private val context: Context,
) : ViewModel() {
    val state = MutableStateFlow(OrderListUiState())
    fun show(dto: OrderDto) = Unit
}
