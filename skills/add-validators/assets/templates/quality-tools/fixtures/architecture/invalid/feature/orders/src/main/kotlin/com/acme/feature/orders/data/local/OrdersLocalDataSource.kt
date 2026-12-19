package com.acme.feature.orders.data.local

internal val Context.ordersStore by preferencesDataStore(name = "orders")

internal class OrdersLocalDataSource {
    fun orders() = Room.databaseBuilder(context, OrdersDatabase::class.java, "orders").allowMainThreadQueries().build()
    fun sync() = GlobalScope.launch { }
}

@Database(entities = [OrderEntity::class], version = 1, exportSchema = false)
internal abstract class OrdersDatabase
