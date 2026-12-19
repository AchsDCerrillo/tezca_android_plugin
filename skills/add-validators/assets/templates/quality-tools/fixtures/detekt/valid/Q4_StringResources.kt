package fixture.valid

@Composable
fun EmptyOrders() {
    Text(stringResource(R.string.orders_empty))
    Icon(Icons.Default.Info, contentDescription = null)
}

@Composable
fun OrderCount(count: Int, price: String) {
    Text("$count")
    Text("${price} · $count")
}

@Preview
@Composable
private fun EmptyOrdersPreview() {
    Text("Preview only")
}
