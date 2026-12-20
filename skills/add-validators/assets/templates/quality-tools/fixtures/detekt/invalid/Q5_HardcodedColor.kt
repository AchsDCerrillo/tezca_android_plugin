package fixture.invalid

@Composable
fun Badge() {
    Box(Modifier.background(Color(0xFFFF0000)))
    Text(stringResource(R.string.badge), color = Color.White)
}
