package com.acme.feature.orders.navigation

@Serializable
data object OrderListKey : NavKey

fun EntryProviderScope<NavKey>.ordersEntries(navigator: Navigator) {
    entry<OrderListKey> { OrderListRoute() }
}
