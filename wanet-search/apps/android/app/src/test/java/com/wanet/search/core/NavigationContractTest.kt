package com.wanet.search.core

import org.junit.Assert.assertEquals
import org.junit.Test

class NavigationContractTest {
    @Test fun domainUsesHttps() = assertEquals("https://chat.wanet.com", BrowserNavigationService.resolve("chat.wanet.com"))
    @Test fun urlKeepsScheme() = assertEquals("https://wanet.com", BrowserNavigationService.resolve("https://wanet.com"))
    @Test fun termsUseWanetSearch() = assertEquals("https://wanet.com/search?q=hello+wanet", BrowserNavigationService.resolve("hello wanet"))
    @Test fun internalPageIsRecognized() = assertEquals("wanet://newtab", BrowserNavigationService.resolve("wanet://newtab"))
}
