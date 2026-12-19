package fixture.invalid

@Composable
fun EmptyOrders(count: Int) {
    Text("No orders yet")
    Text("Total: $count")
    Icon(Icons.Default.Info, contentDescription = "Information")
}
