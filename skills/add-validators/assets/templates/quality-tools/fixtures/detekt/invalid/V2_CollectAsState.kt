package fixture.invalid

@Composable
fun OrdersRoute(viewModel: OrdersViewModel) {
    val state by viewModel.state.collectAsState()
}
