package fixture.invalid

@Composable
fun EmptyOrders() {
    Text("No orders yet")
    Icon(Icons.Default.Info, contentDescription = "Information")
}
