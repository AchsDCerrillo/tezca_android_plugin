package com.acme.shop.feature.orders.presentation.list

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.acme.shop.feature.orders.domain.model.Order
import com.acme.shop.feature.orders.domain.repository.OrdersRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import javax.inject.Inject

@HiltViewModel
internal class OrderListViewModel @Inject constructor(
    private val repository: OrdersRepository,
) : ViewModel() {
    val orders = MutableStateFlow<List<Order>>(emptyList())

    fun load() {
        viewModelScope.launch(Dispatchers.IO) {
            repository.observeOrders().collect { orders.value = it }
        }
    }
}
