package com.acme.feature.orders.presentation.list

import com.acme.feature.orders.domain.usecase.ObserveOrdersUseCase
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.receiveAsFlow

@HiltViewModel
internal class OrderListViewModel @Inject constructor(
    private val observeOrders: ObserveOrdersUseCase,
    private val savedStateHandle: SavedStateHandle,
) : ViewModel() {
    private val _state = MutableStateFlow(OrderListUiState())
    val state = _state.asStateFlow()
    private val eventChannel = Channel<OrderListEvent>(Channel.BUFFERED)
    val events = eventChannel.receiveAsFlow()
}
