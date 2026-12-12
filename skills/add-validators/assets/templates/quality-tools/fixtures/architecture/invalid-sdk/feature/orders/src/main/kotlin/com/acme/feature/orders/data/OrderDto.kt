package com.acme.feature.orders.data

internal data class OrderDto(val id: Long)

internal fun orders() = SdkLocator.get<GetOrdersUseCase>()
