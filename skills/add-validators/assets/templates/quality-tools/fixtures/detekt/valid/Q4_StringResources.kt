package fixture.valid

@Composable
fun EmptyOrders() {
    Text(stringResource(R.string.orders_empty))
    Icon(Icons.Default.Info, contentDescription = null)
}

@Preview
@Composable
private fun EmptyOrdersPreview() {
    Text("Preview only")
}
