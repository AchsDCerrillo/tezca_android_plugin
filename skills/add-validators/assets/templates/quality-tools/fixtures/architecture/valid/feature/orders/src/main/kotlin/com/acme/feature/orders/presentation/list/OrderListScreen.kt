package com.acme.feature.orders.presentation.list

@Composable
internal fun OrderListRoute(viewModel: OrderListViewModel = hiltViewModel()) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    OrderListScreen(state = state, onAction = viewModel::onAction)
}

@Composable
internal fun OrderListScreen(state: OrderListUiState, onAction: (OrderListAction) -> Unit, modifier: Modifier = Modifier) {
}
