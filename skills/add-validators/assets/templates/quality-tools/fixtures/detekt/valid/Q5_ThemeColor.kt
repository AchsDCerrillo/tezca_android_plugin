package fixture.valid

@Composable
fun Badge() {
    Box(Modifier.background(MaterialTheme.colorScheme.error))
    Text(stringResource(R.string.badge), color = MaterialTheme.colorScheme.onError, modifier = Modifier.background(Color.Transparent))
}
