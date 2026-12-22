package com.wanet.search.core

import java.net.URLEncoder
import java.nio.charset.StandardCharsets

/** Central URL interpretation shared by browser shells. */
object BrowserNavigationService {
    private val domainPattern = Regex("^(?=.{1,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\\.)+[a-zA-Z]{2,63}(?::\\d{1,5})?(?:/.*)?$")

    fun resolve(input: String, searchBaseUrl: String = "https://wanet.com/search?q="): String {
        val value = input.trim()
        require(value.isNotEmpty()) { "La saisie est vide" }

        if (value.startsWith("https://", true) || value.startsWith("http://", true)) {
            return value
        }
        if (value.startsWith("wanet://", true)) return value
        if (domainPattern.matches(value)) return "https://$value"

        val query = URLEncoder.encode(value, StandardCharsets.UTF_8.name())
        return "$searchBaseUrl$query"
    }
}
