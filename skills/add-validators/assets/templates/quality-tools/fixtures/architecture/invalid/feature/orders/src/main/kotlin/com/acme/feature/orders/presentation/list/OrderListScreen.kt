package com.acme.feature.orders.presentation.list

@Composable
internal fun OrderListScreen(viewModel: OrderListViewModel) {
    val state by viewModel.state.collectAsStateWithLifecycle()
}
