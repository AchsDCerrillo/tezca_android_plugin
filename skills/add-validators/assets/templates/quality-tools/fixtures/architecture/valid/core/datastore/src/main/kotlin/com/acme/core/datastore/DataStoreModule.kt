package com.acme.core.datastore

private val Context.appDataStore by preferencesDataStore(name = "app")
