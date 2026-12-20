package fixture.valid

@Composable
fun OrdersRoute(viewModel: OrdersViewModel) {
    val state by viewModel.state.collectAsStateWithLifecycle()
}
