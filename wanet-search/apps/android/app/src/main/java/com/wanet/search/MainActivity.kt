package com.wanet.search

import android.app.DownloadManager
import android.content.Context
import android.graphics.Bitmap
import android.net.Uri
import android.util.Base64
import android.os.Bundle
import android.webkit.SslErrorHandler
import android.webkit.URLUtil
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.snapshots.SnapshotStateList
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.compose.ui.viewinterop.AndroidView
import androidx.webkit.ProfileStore
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import com.wanet.search.security.AccountVault
import com.wanet.search.security.WanetAccount
import com.wanet.search.core.BrowserNavigationService
import com.wanet.search.data.BrowserEntry
import com.wanet.search.data.BrowserProfile
import com.wanet.search.data.BrowserStore
import com.wanet.search.data.BrowserTab
import com.wanet.search.data.DownloadEntry
import java.util.UUID
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.security.KeyFactory
import java.security.MessageDigest
import java.security.Signature
import java.security.spec.RSAPublicKeySpec
import org.json.JSONObject

private data class BrowserPalette(val ink: Color, val muted: Color, val accent: Color, val canvas: Color, val surface: Color, val secondary: Color)
private val LightPalette = BrowserPalette(Color(0xFF151719), Color(0xFF687078), Color(0xFF008C78), Color(0xFFF7F8FA), Color.White, Color(0xFFF0F2F4))
private val DarkPalette = BrowserPalette(Color(0xFFF4F5F6), Color(0xFFA8B0B7), Color(0xFF26B99E), Color(0xFF111315), Color(0xFF1A1D20), Color(0xFF24282C))
private val LocalPalette = staticCompositionLocalOf { LightPalette }

class MainActivity : ComponentActivity() {
    private val engines = linkedMapOf<String, WebView>()
    private lateinit var vault: AccountVault
    private var savedAccounts by mutableStateOf<List<WanetAccount>>(emptyList())
    private var oidcNotice by mutableStateOf("")
    private var oauthWebView: WebView? = null
    private var oauthReturnUrl: String? = null
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        window.statusBarColor = android.graphics.Color.TRANSPARENT
        window.navigationBarColor = android.graphics.Color.TRANSPARENT
        WindowInsetsControllerCompat(window, window.decorView).isAppearanceLightStatusBars = false
        WindowInsetsControllerCompat(window, window.decorView).isAppearanceLightNavigationBars = false
        vault = AccountVault(this)
        savedAccounts = vault.accounts()
        handleCallback(intent?.data)
        setContent {
            CompositionLocalProvider(LocalPalette provides if (androidx.compose.foundation.isSystemInDarkTheme()) DarkPalette else LightPalette) {
                MaterialTheme { BrowserScreen(engines, savedAccounts, ::startWanetLogin, ::handleCallback, oidcNotice, { oidcNotice = "" }) }
            }
        }
    }
    override fun onNewIntent(intent: android.content.Intent) { super.onNewIntent(intent); setIntent(intent); handleCallback(intent.data) }
    private fun startWanetLogin(view: WebView) {
        oauthWebView = view
        oauthReturnUrl = view.url?.takeIf { !it.startsWith("https://auth.wanet.com/") }
        val verifier = Base64.encodeToString(ByteArray(32).also { java.security.SecureRandom().nextBytes(it) }, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)
        val challenge = Base64.encodeToString(MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray()), Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)
        val state = UUID.randomUUID().toString() + UUID.randomUUID().toString()
        val nonce = UUID.randomUUID().toString() + UUID.randomUUID().toString()
        vault.savePending(JSONObject().put("verifier", verifier).put("state", state).put("nonce", nonce))
        val params = listOf("client_id" to "wanet-search.android", "redirect_uri" to "wanetsearch://oauth/callback", "response_type" to "code", "scope" to "openid profile email offline_access", "state" to state, "nonce" to nonce, "code_challenge" to challenge, "code_challenge_method" to "S256", "prompt" to "select_account")
        view.loadUrl("https://auth.wanet.com/oauth/authorize?" + params.joinToString("&") { (k,v) -> "$k=" + URLEncoder.encode(v, "UTF-8") })
    }
    private fun handleCallback(uri: Uri?): Boolean {
        if (uri?.scheme != "wanetsearch" || uri.host != "oauth" || uri.path != "/callback") return false
        val pending = vault.pending()
        if (pending == null || uri.getQueryParameter("state") != pending.optString("state") || uri.getQueryParameter("error") != null) {
            vault.clearPending(); oidcNotice = "La connexion Wanet a été annulée ou a expiré."; restoreAfterOAuth(); return true
        }
        val code = uri.getQueryParameter("code") ?: run { oidcNotice = "La réponse de connexion est invalide."; return true }
        Thread {
            try {
                val token = postForm("https://auth.wanet.com/oauth/token", mapOf("grant_type" to "authorization_code", "client_id" to "wanet-search.android", "redirect_uri" to "wanetsearch://oauth/callback", "code" to code, "code_verifier" to pending.getString("verifier")))
                val claims = verifyIdToken(token.getString("id_token"), pending.getString("nonce"))
                val account = WanetAccount(claims.getString("sub"), claims.optString("name", claims.optString("preferred_username", "Compte Wanet")), claims.optString("email"), token.getString("access_token"), token.optString("refresh_token"), System.currentTimeMillis() + token.optLong("expires_in") * 1000)
                runOnUiThread { vault.clearPending(); savedAccounts = vault.accounts().filterNot { it.subject == account.subject } + account; vault.saveAccount(account); oidcNotice = "Compte Wanet connecté : ${account.name}"; restoreAfterOAuth() }
            } catch (_: Exception) { runOnUiThread { vault.clearPending(); oidcNotice = "Connexion Wanet impossible. Vérifiez le réseau CongoNet et le service Compte."; restoreAfterOAuth() } }
        }.start()
        return true
    }
    private fun restoreAfterOAuth() { oauthReturnUrl?.let { url -> oauthWebView?.loadUrl(url) }; oauthWebView = null; oauthReturnUrl = null }
    private fun postForm(endpoint: String, fields: Map<String,String>): JSONObject {
        val conn = URL(endpoint).openConnection() as HttpURLConnection
        conn.requestMethod = "POST"; conn.connectTimeout = 7000; conn.readTimeout = 7000; conn.doOutput = true
        conn.setRequestProperty("Content-Type", "application/x-www-form-urlencoded")
        conn.outputStream.use { it.write(fields.entries.joinToString("&") { (k,v) -> URLEncoder.encode(k,"UTF-8")+"="+URLEncoder.encode(v,"UTF-8") }.toByteArray()) }
        val code = conn.responseCode
        val payload = (if (code in 200..299) conn.inputStream else conn.errorStream).bufferedReader().use { it.readText() }
        if (code !in 200..299) throw IllegalStateException("OIDC token endpoint failed")
        return JSONObject(payload)
    }
    private fun verifyIdToken(jwt: String, expectedNonce: String): JSONObject {
        val parts = jwt.split('.'); require(parts.size == 3)
        fun decode(value: String) = Base64.decode(value, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)
        val header = JSONObject(String(decode(parts[0])))
        val claims = JSONObject(String(decode(parts[1])))
        require(header.getString("alg") == "RS256" && claims.getString("iss") == "https://auth.wanet.com" && claims.getString("aud") == "wanet-search.android" && claims.getString("nonce") == expectedNonce && claims.getLong("exp") > System.currentTimeMillis()/1000)
        val keys = JSONObject(URL("https://auth.wanet.com/oauth/jwks").readText()).getJSONArray("keys")
        val jwk = (0 until keys.length()).map { keys.getJSONObject(it) }.first { it.optString("kid") == header.getString("kid") }
        val modulus = java.math.BigInteger(1, decode(jwk.getString("n"))); val exponent = java.math.BigInteger(1, decode(jwk.getString("e")))
        val publicKey = KeyFactory.getInstance("RSA").generatePublic(RSAPublicKeySpec(modulus, exponent))
        val signature = Signature.getInstance("SHA256withRSA"); signature.initVerify(publicKey); signature.update((parts[0]+"."+parts[1]).toByteArray())
        require(signature.verify(decode(parts[2])))
        return claims
    }
    override fun onDestroy() {
        engines.values.toList().forEach { it.stopLoading(); it.destroy() }
        engines.clear()
        super.onDestroy()
    }
}

@Suppress("SetJavaScriptEnabled")
@Composable
private fun BrowserScreen(engines: MutableMap<String, WebView>, accounts: List<WanetAccount>, onConnectWanet: (WebView) -> Unit, onOidcCallback: (Uri?) -> Boolean, oidcNotice: String, dismissOidcNotice: () -> Unit) {
    val context = LocalContext.current
    val palette = LocalPalette.current
    val store = remember { BrowserStore(context) }
    val profileSupported = remember { WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE) }
    LaunchedEffect(profileSupported) {
        if (profileSupported) runCatching {
            ProfileStore.getInstance().allProfileNames.filter { it.startsWith("private_") }.forEach { ProfileStore.getInstance().deleteProfile(it) }
        }
    }
    var profiles by remember { mutableStateOf(store.profiles()) }
    var profileId by remember { mutableStateOf("default") }
    var tabs by remember { mutableStateOf(store.tabs(profileId).ifEmpty { listOf(BrowserTab("tab_" + UUID.randomUUID(), profileId)) }) }
    var selectedId by remember { mutableStateOf(store.selectedTab(profileId)?.takeIf { id -> tabs.any { it.id == id } } ?: tabs.first().id) }
    var address by remember { mutableStateOf(tabs.firstOrNull { it.id == selectedId }?.url.orEmpty()) }
    var currentUrl by remember { mutableStateOf(address) }
    var title by remember { mutableStateOf(tabs.firstOrNull { it.id == selectedId }?.title ?: "Nouvel onglet") }
    var loading by remember { mutableStateOf(false) }
    var failed by remember { mutableStateOf(false) }
    var typed by remember { mutableStateOf(false) }
    var showTabs by remember { mutableStateOf(false) }
    var showMenu by remember { mutableStateOf(false) }
    var showProfiles by remember { mutableStateOf(false) }
    var panel by remember { mutableStateOf("") }
    var createProfile by remember { mutableStateOf(false) }
    var profileName by remember { mutableStateOf("") }
    var notice by remember { mutableStateOf("") }
    val focusManager = LocalFocusManager.current
    val selected = tabs.firstOrNull { it.id == selectedId } ?: tabs.first()
    val webView = engines[engineKey(profileId, selected)]

    fun persist(next: List<BrowserTab> = tabs, selection: String = selectedId) {
        tabs = next
        store.saveTabs(profileId, next, selection)
    }
    fun selectTab(tab: BrowserTab) {
        selectedId = tab.id
        address = tab.url
        currentUrl = tab.url
        title = tab.title
        loading = false
        failed = false
        store.saveTabs(profileId, tabs, tab.id)
        showTabs = false
    }
    fun newTab(private: Boolean = false) {
        val id = (if (private) "private_" else "tab_") + UUID.randomUUID().toString().replace("-", "")
        val tab = BrowserTab(id, profileId, isPrivate = private)
        val next = tabs + tab
        tabs = next
        selectedId = tab.id
        address = ""
        currentUrl = ""
        title = "Nouvel onglet"
        failed = false
        store.saveTabs(profileId, next, tab.id)
        showTabs = false
    }
    fun closeTab(tab: BrowserTab) {
        engines.remove(engineKey(profileId, tab))?.apply { stopLoading(); destroy() }
        val next = tabs.filterNot { it.id == tab.id }.ifEmpty { listOf(BrowserTab("tab_" + UUID.randomUUID(), profileId)) }
        if (tab.isPrivate && profileSupported) runCatching { ProfileStore.getInstance().deleteProfile(webkitProfileName(profileId, tab)) }
        val target = next.first()
        tabs = next
        selectTab(target)
    }
    fun navigate(input: String) {
        val url = runCatching { BrowserNavigationService.resolve(input) }.getOrNull() ?: run { notice = "Saisissez une adresse ou des mots-clés."; return }
        typed = false
        focusManager.clearFocus()
        if (url == "wanet://newtab") {
            currentUrl = ""; address = ""; failed = false
            persist(tabs.map { if (it.id == selectedId) it.copy(url = "", title = "Nouvel onglet") else it })
            return
        }
        currentUrl = url
        address = url
        failed = false
        val next = tabs.map { if (it.id == selectedId) it.copy(url = url, title = url) else it }
        persist(next)
        engines[engineKey(profileId, selected)]?.loadUrl(url)
    }
    fun switchProfile(profile: BrowserProfile) {
        persist()
        profileId = profile.id
        profiles = store.profiles()
        val restored = store.tabs(profile.id).ifEmpty { listOf(BrowserTab("tab_" + UUID.randomUUID(), profile.id)) }
        tabs = restored
        selectedId = store.selectedTab(profile.id)?.takeIf { id -> restored.any { it.id == id } } ?: restored.first().id
        val tab = restored.first { it.id == selectedId }
        store.saveTabs(profile.id, restored, selectedId)
        address = tab.url; currentUrl = tab.url; title = tab.title; failed = false
        showProfiles = false
    }
    fun onPage(tab: BrowserTab, url: String, pageTitle: String, finished: Boolean) {
        val normalizedTitle = pageTitle.ifBlank { url }.take(200)
        val next = tabs.map { if (it.id == tab.id) it.copy(url = url, title = normalizedTitle) else it }
        tabs = next
        if (!tab.isPrivate) {
            store.saveTabs(profileId, next, selectedId)
            if (finished) store.visit(profileId, url, normalizedTitle)
        }
        if (selectedId == tab.id) {
            currentUrl = url; address = url; title = normalizedTitle
            if (finished) loading = false
        }
    }

    BackHandler(enabled = webView?.canGoBack() == true) { webView?.goBack() }
    val isHome = currentUrl.isBlank() && panel.isBlank()
    val isDarkTheme = androidx.compose.foundation.isSystemInDarkTheme()
    SideEffect {
        (context as? ComponentActivity)?.window?.let { activeWindow ->
            WindowInsetsControllerCompat(activeWindow, activeWindow.decorView).apply {
                isAppearanceLightStatusBars = !isHome && !isDarkTheme
                isAppearanceLightNavigationBars = !isHome && !isDarkTheme
            }
        }
    }
    Column(Modifier.fillMaxSize().background(if (isHome) Color(0xFF090B0D) else palette.canvas).statusBarsPadding().navigationBarsPadding()) {
        if (isHome) {
            Row(Modifier.fillMaxWidth().padding(horizontal = 22.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("⌂", color = Color.White, fontSize = 29.sp, modifier = Modifier.clickable { navigate("wanet://newtab") })
                Spacer(Modifier.weight(1f))
                Text("I", color = Color.White, modifier = Modifier.size(34.dp).clip(CircleShape).background(Color(0xFF886B61)).wrapContentSize(Alignment.Center).clickable { showProfiles = true })
                DropdownMenu(showProfiles, { showProfiles = false }) {
                    profiles.forEach { item -> DropdownMenuItem(text = { Text(if (item.id == profileId) "✓  ${item.name}" else item.name) }, onClick = { switchProfile(item) }) }
                    accounts.forEach { account -> DropdownMenuItem(text = { Text("${account.name} · ${account.email}") }, onClick = {
                        val subjectHash = MessageDigest.getInstance("SHA-256").digest(account.subject.toByteArray()).take(18).joinToString("") { "%02x".format(it) }
                        switchProfile(store.addProfile("${account.name} · ${account.email}", "wanet_$subjectHash"))
                    }) }
                    DropdownMenuItem(text = { Text("Se connecter avec Wanet") }, onClick = { showProfiles = false; webView?.let(onConnectWanet) })
                }
                Spacer(Modifier.width(22.dp))
                Text("${tabs.size}", color = Color.White, modifier = Modifier.size(34.dp).clip(RoundedCornerShape(7.dp)).background(Color(0xFF26292B)).wrapContentSize(Alignment.Center).clickable { showTabs = true })
                Spacer(Modifier.width(18.dp))
                Box {
                    Text("⋮", color = Color.White, fontSize = 26.sp, modifier = Modifier.clickable { showMenu = true })
                    DropdownMenu(showMenu, { showMenu = false }) {
                        DropdownMenuItem(text = { Text("Nouvel onglet") }, onClick = { newTab(); showMenu = false })
                        DropdownMenuItem(text = { Text("Nouvel onglet privé") }, enabled = profileSupported, onClick = { newTab(true); showMenu = false })
                        DropdownMenuItem(text = { Text("Favoris") }, onClick = { panel = "bookmarks"; showMenu = false })
                        DropdownMenuItem(text = { Text("Historique") }, onClick = { panel = "history"; showMenu = false })
                        DropdownMenuItem(text = { Text("Téléchargements") }, onClick = { panel = "downloads"; showMenu = false })
                    }
                }
                DropdownMenu(showTabs, { showTabs = false }) {
                    DropdownMenuItem(text = { Text("Nouvel onglet") }, onClick = { newTab() })
                    tabs.forEach { tab -> DropdownMenuItem(text = { Text((if (tab.id == selectedId) "✓ " else "") + tab.title.take(24)) }, onClick = { selectTab(tab) }) }
                }
            }
        } else {
            Row(Modifier.fillMaxWidth().background(palette.surface).padding(horizontal = 8.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                IconButton("‹", webView?.canGoBack() == true) { webView?.goBack() }
                IconButton("›", webView?.canGoForward() == true) { webView?.goForward() }
                IconButton("+", true) { newTab() }
                Row(Modifier.weight(1f).heightIn(min = 46.dp).clip(RoundedCornerShape(24.dp)).background(palette.secondary).padding(horizontal = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(if (currentUrl.startsWith("https://")) "◈" else "⌕", color = palette.accent)
                    Spacer(Modifier.width(8.dp))
                    BasicTextField(address, { address = it; typed = true }, Modifier.weight(1f), singleLine = true,
                        textStyle = TextStyle(color = palette.ink, fontSize = 15.sp), cursorBrush = androidx.compose.ui.graphics.SolidColor(palette.accent),
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Go), keyboardActions = KeyboardActions(onGo = { navigate(address) }),
                        decorationBox = { inner -> Box { if (address.isEmpty()) Text("Rechercher ou saisir une adresse", color = palette.muted, fontSize = 14.sp); inner() } })
                }
                Box {
                    Text("I", color = Color.White, modifier = Modifier.size(32.dp).clip(CircleShape).background(Color(0xFF886B61)).wrapContentSize(Alignment.Center).clickable { showProfiles = true })
                    DropdownMenu(showProfiles, { showProfiles = false }) {
                        profiles.forEach { item -> DropdownMenuItem(text = { Text(if (item.id == profileId) "✓  ${item.name}" else item.name) }, onClick = { switchProfile(item) }) }
                        if (accounts.isNotEmpty()) HorizontalDivider()
                        accounts.forEach { account -> DropdownMenuItem(text = { Text("${account.name} · ${account.email}") }, onClick = {
                            val subjectHash = MessageDigest.getInstance("SHA-256").digest(account.subject.toByteArray()).take(18).joinToString("") { "%02x".format(it) }
                            val stableId = "wanet_$subjectHash"
                            switchProfile(store.addProfile("${account.name} · ${account.email}", stableId))
                        }) }
                        HorizontalDivider()
                        DropdownMenuItem(text = { Text("Se connecter avec Wanet") }, onClick = { webView?.let(onConnectWanet); showProfiles = false })
                        DropdownMenuItem(text = { Text(if (profileSupported) "Nouveau profil isolé" else "Profils isolés indisponibles sur ce WebView") }, enabled = profileSupported, onClick = { createProfile = true; showProfiles = false })
                        DropdownMenuItem(text = { Text("Ouvrir Wanet Compte") }, onClick = { navigate("compte.wanet.com"); showProfiles = false })
                    }
                }
                Box {
                    Text("⋮", color = palette.ink, fontSize = 23.sp, modifier = Modifier.clickable { showMenu = true }.padding(horizontal = 4.dp))
                    DropdownMenu(showMenu, { showMenu = false }) {
                        DropdownMenuItem(text = { Text("Favoris") }, onClick = { panel = "bookmarks"; showMenu = false })
                        DropdownMenuItem(text = { Text("Historique") }, onClick = { panel = "history"; showMenu = false })
                        DropdownMenuItem(text = { Text("Téléchargements") }, onClick = { panel = "downloads"; showMenu = false })
                        DropdownMenuItem(text = { Text("Nouvel onglet") }, onClick = { newTab(); showMenu = false })
                        DropdownMenuItem(text = { Text("Ajouter aux favoris") }, enabled = currentUrl.isNotBlank(), onClick = { store.toggleBookmark(profileId, currentUrl, title); showMenu = false })
                    }
                }
            }
            AnimatedVisibility(typed && address.isNotBlank()) {
                SuggestionList(address, store, profileId, palette, onPick = { navigate(it); typed = false })
            }
            if (selected.isPrivate) Text("Navigation privée · cet onglet ne sera pas conservé", color = palette.muted, fontSize = 11.sp, modifier = Modifier.padding(start = 10.dp, top = 4.dp))
        }
        Box(Modifier.fillMaxSize()) {
            key(engineKey(profileId, selected)) {
                AndroidView(factory = {
                    (engines[engineKey(profileId, selected)] ?: WebView(context).also { view ->
                        if (profileSupported) WebViewCompat.setProfile(view, webkitProfileName(profileId, selected))
                        view.settings.javaScriptEnabled = true
                        view.settings.domStorageEnabled = true
                        view.settings.loadsImagesAutomatically = true
                        view.settings.setSupportMultipleWindows(false)
                        view.settings.javaScriptCanOpenWindowsAutomatically = false
                        view.settings.safeBrowsingEnabled = false
                        view.webChromeClient = WebChromeClient()
                        view.webViewClient = object : WebViewClient() {
                            override fun shouldOverrideUrlLoading(v: WebView, request: WebResourceRequest): Boolean {
                                if (request.url.scheme == "wanetsearch") return onOidcCallback(request.url)
                                return false
                            }
                            override fun onPageStarted(v: WebView, url: String, favicon: Bitmap?) { loading = true; failed = false; onPage(selected, url, v.title ?: url, false) }
                            override fun onPageFinished(v: WebView, url: String) { onPage(selected, url, v.title ?: url, true) }
                            override fun onReceivedError(v: WebView, req: WebResourceRequest, err: WebResourceError) { if (req.isForMainFrame) { loading = false; failed = true } }
                            override fun onReceivedSslError(v: WebView, handler: SslErrorHandler, error: android.net.http.SslError) { handler.cancel(); loading = false; failed = true }
                        }
                        view.setDownloadListener { url, userAgent, contentDisposition, mimeType, _ ->
                            if (selected.isPrivate) { notice = "Les téléchargements ne sont pas disponibles en navigation privée." }
                            else runCatching {
                                val name = URLUtil.guessFileName(url, contentDisposition, mimeType)
                                val request = DownloadManager.Request(Uri.parse(url)).setTitle(name).setDescription(url).setMimeType(mimeType)
                                    .addRequestHeader("User-Agent", userAgent).setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                                    .setDestinationInExternalFilesDir(context, android.os.Environment.DIRECTORY_DOWNLOADS, name)
                                val id = (context.getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager).enqueue(request)
                                store.saveDownload(profileId, id, url, name)
                                notice = "Téléchargement démarré : $name"
                            }.onFailure { notice = "Impossible de démarrer le téléchargement." }
                        }
                        engines[engineKey(profileId, selected)] = view
                    }).also { view ->
                        if (view.parent != null) (view.parent as? android.view.ViewGroup)?.removeView(view)
                        if (selected.url.isNotBlank() && view.url != selected.url) view.loadUrl(selected.url)
                    }
                }, modifier = Modifier.fillMaxSize(), update = { view -> if (view.url.isNullOrBlank() && selected.url.isNotBlank()) view.loadUrl(selected.url) })
            }
            if (currentUrl.isBlank()) NewTab(store, profileId, ::navigate, onPrivate = { newTab(true) }, onModeAi = { navigate("https://ai.wanet.com:8444") }, onPlus = { panel = "services" })
            if (loading && currentUrl.isNotBlank()) Text("Chargement…", color = palette.muted, modifier = Modifier.align(Alignment.TopStart).padding(12.dp))
            if (failed) NetworkError(onRetry = { engines[engineKey(profileId, selected)]?.reload() })
            if (panel.isNotEmpty()) BrowserPanel(panel, store, profileId, onClose = { panel = "" }, onOpen = { url -> panel = ""; navigate(url) })
        }
    }
    if (createProfile) AlertDialog(onDismissRequest = { createProfile = false }, title = { Text("Nouveau profil") },
        text = { OutlinedTextField(profileName, { profileName = it }, label = { Text("Nom du profil") }, singleLine = true) },
        confirmButton = { TextButton(onClick = { if (profileName.isNotBlank()) { val next = store.addProfile(profileName); profiles = store.profiles(); switchProfile(next) }; profileName = ""; createProfile = false }) { Text("Créer") } },
        dismissButton = { TextButton(onClick = { createProfile = false }) { Text("Annuler") } })
    if (notice.isNotBlank()) AlertDialog(onDismissRequest = { notice = "" }, text = { Text(notice) }, confirmButton = { TextButton(onClick = { notice = "" }) { Text("OK") } })
    if (oidcNotice.isNotBlank()) AlertDialog(onDismissRequest = dismissOidcNotice, text = { Text(oidcNotice) }, confirmButton = { TextButton(onClick = dismissOidcNotice) { Text("OK") } })
}

private fun engineKey(profile: String, tab: BrowserTab) = "$profile:${tab.id}"
private fun webkitProfileName(profile: String, tab: BrowserTab): String = if (tab.isPrivate) "private_" + tab.id.filter { it.isLetterOrDigit() } else "profile_" + MessageDigest.getInstance("SHA-256").digest(profile.toByteArray()).take(20).joinToString("") { "%02x".format(it) }

@Composable
private fun NewTab(store: BrowserStore, profileId: String, onNavigate: (String) -> Unit, onPrivate: () -> Unit, onModeAi: () -> Unit, onPlus: () -> Unit) {
    val ink = Color(0xFFF2F3F4); val muted = Color(0xFFA8ADB1); val panel = Color(0xFF191C1E); val accent = Color(0xFF25D5BF)
    var query by remember { mutableStateOf("") }
    val focus = LocalFocusManager.current
    val searchRequester = remember { FocusRequester() }
    fun submit() { if (query.isNotBlank()) { onNavigate(query); focus.clearFocus() } }
    val news = listOf(
        News("Ligue des Nations – L’Espagne renverse la Croatie pour filer en quarts de finale", "Eurosport", "10h", 0),
        News("Actualité | CAN U23 2027 : les Léopards renversent la Mauritanie et se relancent", "africatopsports.com", "6h", 1),
        News("MyTube lance de nouveaux outils pour les créateurs", "mytube.wanet.com", "12h", 2)
    )
    Box(Modifier.fillMaxSize().background(Color(0xFF090B0D))) {
      AbstractWanetBackground(Modifier.matchParentSize())
      LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(start = 24.dp, end = 24.dp, top = 48.dp, bottom = 24.dp), verticalArrangement = Arrangement.spacedBy(18.dp)) {
        item {
            Text(buildAnnotatedString { withStyle(SpanStyle(color = Color.White, fontWeight = FontWeight.Bold)) { append("Wanet") }; withStyle(SpanStyle(color = Color(0xFF999DA0), fontWeight = FontWeight.Bold)) { append("Search") } }, fontSize = 38.sp, letterSpacing = (-1.8).sp, modifier = Modifier.fillMaxWidth().padding(top = 24.dp, bottom = 18.dp), textAlign = androidx.compose.ui.text.style.TextAlign.Center)
            Row(Modifier.fillMaxWidth().heightIn(min = 62.dp).clip(CircleShape).background(Color(0xFF24282A)).padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("⌕", color = ink, fontSize = 26.sp); Spacer(Modifier.width(14.dp))
                BasicTextField(query, { query = it }, Modifier.weight(1f).focusRequester(searchRequester), singleLine = true, textStyle = TextStyle(color = ink, fontSize = 16.sp), cursorBrush = androidx.compose.ui.graphics.SolidColor(accent), keyboardOptions = KeyboardOptions(imeAction = ImeAction.Go), keyboardActions = KeyboardActions(onGo = { submit() }), decorationBox = { inner -> Box { if (query.isEmpty()) Text("Rechercher ou saisir une adresse", color = muted); inner() } })
                Text("🎙", color = ink, modifier = Modifier.clickable { searchRequester.requestFocus() }.padding(horizontal = 8.dp))
                Text("◎", color = ink, fontSize = 21.sp, modifier = Modifier.clickable { searchRequester.requestFocus() }.padding(start = 6.dp))
            }
            if (query.isNotBlank()) SuggestionList(query, store, profileId, BrowserPalette(ink, muted, accent, Color(0xFF090B0D), panel, Color(0xFF25292B)), onPick = { onNavigate(it); focus.clearFocus() })
        }
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                HomePill("⌕  Mode IA", Modifier.weight(1f), ink, panel, onModeAi)
                HomePill("♧  Navigation privée", Modifier.weight(1f), ink, panel, onPrivate)
            }
        }
        item {
            Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(28.dp)).background(Color(0xFF171A1C)).padding(vertical = 15.dp).horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.SpaceEvenly) {
                listOf("⌕" to "WanetSearch", "☏" to "CongoChat", "▶" to "MyTube", "◆" to "Students", "⠿" to "Plus").forEachIndexed { index, pair ->
                    Column(Modifier.width(78.dp).clickable { when(index) { 0 -> onNavigate("wanet.com"); 1 -> onNavigate("congochat.wanet.com"); 2 -> onNavigate("mytube.wanet.com"); 3 -> onNavigate("students.wanet.com"); else -> onPlus() } }, horizontalAlignment = Alignment.CenterHorizontally) {
                        Box(Modifier.size(54.dp).clip(CircleShape).background(Color(0xFF24282A)), contentAlignment = Alignment.Center) { Text(pair.first, color = if(index == 4) ink else accent, fontSize = 26.sp, fontWeight = FontWeight.SemiBold) }
                        Spacer(Modifier.height(7.dp)); Text(pair.second, color = ink, fontSize = 12.sp, maxLines = 1)
                    }
                }
            }
        }
        item { Row(verticalAlignment = Alignment.CenterVertically) { Text("Pour vous", color = ink, fontSize = 22.sp, fontWeight = FontWeight.Bold); Spacer(Modifier.weight(1f)); Text("Plus d’actualités  ›", color = muted, fontSize = 13.sp, modifier = Modifier.clip(CircleShape).background(panel).clickable { onNavigate("wanet.com/search?q=actualités") }.padding(horizontal = 14.dp, vertical = 10.dp)) } }
        items(news) { item -> NewsCard(item, ink, muted, panel, onClick = { onNavigate("wanet.com/search?q=" + item.source) }) }
      }
    }
}

private data class News(val title: String, val source: String, val age: String, val art: Int)

@Composable private fun HomePill(label: String, modifier: Modifier, ink: Color, panel: Color, click: () -> Unit) {
    Box(modifier.height(58.dp).clip(CircleShape).background(panel).clickable(onClick = click), contentAlignment = Alignment.Center) { Text(label, color = ink, fontSize = 14.sp, maxLines = 1) }
}

@Composable private fun NewsCard(item: News, ink: Color, muted: Color, panel: Color, onClick: () -> Unit) {
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(27.dp)).background(panel).clickable(onClick = onClick).padding(16.dp)) {
        Row(verticalAlignment = Alignment.Top) {
            Text(item.title, color = ink, fontSize = 17.sp, lineHeight = 23.sp, maxLines = 3, modifier = Modifier.weight(1f).padding(end = 10.dp))
            NewsArt(item.art, Modifier.width(118.dp).height(86.dp).clip(RoundedCornerShape(17.dp)))
        }
        Spacer(Modifier.height(12.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(28.dp).clip(CircleShape).background(Color(0xFF050607)), contentAlignment = Alignment.Center) { Text(if(item.art == 2) "▶" else "✦", color = Color.White, fontSize = 12.sp) }
            Text("  ${item.source} · ${item.age}", color = muted, fontSize = 13.sp, modifier = Modifier.weight(1f))
            Text("•", color = muted, fontSize = 19.sp, modifier = Modifier.padding(horizontal = 12.dp))
            Text("⋮", color = muted, fontSize = 20.sp)
        }
    }
}

@Composable private fun NewsArt(kind: Int, modifier: Modifier = Modifier) {
    Canvas(modifier) {
        val w = size.width; val h = size.height
        val sky = when(kind) { 0 -> Color(0xFF394457); 1 -> Color(0xFF7896A0); else -> Color(0xFF30204B) }
        drawRect(Brush.verticalGradient(listOf(sky, Color(0xFF12191A))), size = size)
        if (kind < 2) {
            drawRect(Color(0xFF28603B), topLeft = Offset(0f,h*.60f), size = androidx.compose.ui.geometry.Size(w,h*.40f))
            for(i in 0..6) drawLine(Color(0xFFDCE7D8).copy(alpha=.36f), Offset(w*i/6f,h*.61f), Offset(w*i/6f,h), 1f)
            drawCircle(Color(0xFFE9E4D5), w*.07f, Offset(w*.70f,h*.48f))
            drawOval(Color(0xFFEBECE7), topLeft = Offset(w*.64f,h*.38f), size = androidx.compose.ui.geometry.Size(w*.13f,h*.38f))
            drawCircle(Color(0xFF101519), w*.07f, Offset(w*.70f,h*.32f))
        } else {
            drawRect(Color(0xFF101216), topLeft = Offset(0f,h*.62f), size = androidx.compose.ui.geometry.Size(w,h*.38f))
            for(i in 0..3) drawRect(Color(0xFF414B54), topLeft = Offset(w*(.12f+i*.20f),h*.25f), size = androidx.compose.ui.geometry.Size(w*.04f,h*.24f))
            drawCircle(Color(0xFF25D5BF), w*.13f, Offset(w*.72f,h*.48f))
            drawRoundRect(Color(0xFF22262A), topLeft = Offset(w*.15f,h*.55f), size = androidx.compose.ui.geometry.Size(w*.68f,h*.24f), cornerRadius = androidx.compose.ui.geometry.CornerRadius(8f))
        }
    }
}

@Composable private fun AbstractWanetBackground(modifier: Modifier = Modifier) {
    Canvas(modifier) {
        drawRect(Color(0xFF090B0D), size = size)
        drawOval(Brush.linearGradient(listOf(Color(0xFF202326), Color(0x00090B0D))), topLeft = Offset(size.width*.15f,-size.height*.36f), size = androidx.compose.ui.geometry.Size(size.width*1.15f,size.height*.52f))
        drawOval(Brush.linearGradient(listOf(Color(0xFF15181A), Color(0x00090B0D))), topLeft = Offset(-size.width*.50f,size.height*.12f), size = androidx.compose.ui.geometry.Size(size.width*1.12f,size.height*.43f))
        drawOval(Color(0xFF101315).copy(alpha=.55f), topLeft = Offset(size.width*.35f,size.height*.82f), size = androidx.compose.ui.geometry.Size(size.width*1.1f,size.height*.25f))
    }
}

@Composable private fun SuggestionList(query: String, store: BrowserStore, profileId: String, palette: BrowserPalette, onPick: (String) -> Unit) {
    val q = query.trim()
    if (q.isBlank()) return
    val hostSuggestions = listOf("wanet.com", "congochat.wanet.com", "mytube.wanet.com", "students.wanet.com", "compte.wanet.com")
    val local = (store.bookmarks(profileId) + store.history(profileId)).filter { it.title.contains(q, true) || it.url.contains(q, true) }.map { it.url }
    val suggestions = (local + hostSuggestions.filter { it.contains(q, true) } + "https://wanet.com/search?q=" + Uri.encode(q)).distinct().take(6)
    Column(Modifier.fillMaxWidth().padding(top = 6.dp, bottom = 8.dp).clip(RoundedCornerShape(20.dp)).background(palette.surface)) {
        suggestions.forEachIndexed { i, value ->
            Row(Modifier.fillMaxWidth().clickable { onPick(if (i == suggestions.lastIndex && value.contains("/search?q=")) q else value) }.padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(if(value.contains("/search?q=")) "⌕" else "◷", color = palette.accent, fontSize = 18.sp)
                Spacer(Modifier.width(12.dp)); Text(value.removePrefix("https://"), color = palette.ink, fontSize = 14.sp, maxLines = 1)
            }
            if (i != suggestions.lastIndex) HorizontalDivider(color = palette.secondary, modifier = Modifier.padding(horizontal = 14.dp))
        }
    }
}

@Composable
private fun BrowserPanel(kind: String, store: BrowserStore, profile: String, onClose: () -> Unit, onOpen: (String) -> Unit) {
    val palette = LocalPalette.current
    val rows: List<BrowserEntry> = when (kind) { "history" -> store.history(profile); "bookmarks" -> store.bookmarks(profile); else -> emptyList() }
    val downloads: List<DownloadEntry> = if (kind == "downloads") store.downloads(profile) else emptyList()
    Column(Modifier.fillMaxSize().background(palette.canvas).padding(20.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) { Text(kind.replaceFirstChar { it.uppercase() }, color = palette.ink, fontSize = 24.sp, fontWeight = FontWeight.SemiBold); Spacer(Modifier.weight(1f)); Text("Fermer", color = palette.accent, modifier = Modifier.clickable(onClick = onClose).padding(10.dp)) }
        Spacer(Modifier.height(12.dp))
        when (kind) {
            "history" -> LazyColumn { items(rows) { row -> EntryRow(row, palette, onOpen) } }
            "bookmarks" -> LazyColumn { items(rows) { row -> EntryRow(row, palette, onOpen) } }
            "services" -> LazyColumn { items(listOf("Wanet Search" to "wanet.com", "CongoChat" to "congochat.wanet.com", "MyTube" to "mytube.wanet.com", "Wanet Student" to "students.wanet.com", "Wanet Compte" to "compte.wanet.com")) { (name, url) ->
                Column(Modifier.fillMaxWidth().clickable { onOpen(url) }.padding(vertical = 15.dp)) { Text(name, color = palette.ink, fontWeight = FontWeight.Medium); Text(url, color = palette.muted, fontSize = 12.sp); HorizontalDivider(color = palette.secondary) }
            } }
            else -> LazyColumn { items(downloads) { item ->
                val progress = if (item.total > 0) (item.downloaded * 100 / item.total).toInt() else -1
                Column(Modifier.fillMaxWidth().padding(vertical = 10.dp)) {
                    Text(item.fileName, color = palette.ink, fontWeight = FontWeight.Medium)
                    Text(if (progress >= 0) "${item.state} · $progress% · ${formatBytes(item.downloaded)} / ${formatBytes(item.total)}" else item.state, color = palette.muted, fontSize = 12.sp)
                    if (item.state == "En cours" || item.state == "En attente") LinearProgressIndicator(progress = { if (progress >= 0) progress / 100f else 0f }, modifier = Modifier.fillMaxWidth().padding(top = 6.dp), color = palette.accent, trackColor = palette.secondary)
                }
            } }
        }
        if (kind == "history" && rows.isNotEmpty()) Text("Effacer l’historique", color = palette.accent, modifier = Modifier.clickable { store.clearHistory(profile); onClose() }.padding(12.dp))
        if (kind == "downloads" && downloads.isEmpty()) Text("Aucun téléchargement", color = palette.muted)
    }
}

private fun formatBytes(bytes: Long): String = when {
    bytes < 0 -> "—"
    bytes < 1024 -> "$bytes o"
    bytes < 1024 * 1024 -> "%.1f Ko".format(bytes / 1024.0)
    bytes < 1024L * 1024 * 1024 -> "%.1f Mo".format(bytes / (1024.0 * 1024))
    else -> "%.1f Go".format(bytes / (1024.0 * 1024 * 1024))
}

@Composable
private fun EntryRow(entry: BrowserEntry, palette: BrowserPalette, onOpen: (String) -> Unit) {
    Column(Modifier.fillMaxWidth().clickable { onOpen(entry.url) }.padding(vertical = 12.dp)) {
        Text(entry.title.ifBlank { entry.url }, color = palette.ink, fontWeight = FontWeight.Medium, maxLines = 1)
        Text(entry.url, color = palette.muted, fontSize = 12.sp, maxLines = 1)
        HorizontalDivider(color = palette.secondary)
    }
}

@Composable
private fun NetworkError(onRetry: () -> Unit) {
    val palette = LocalPalette.current
    Column(Modifier.fillMaxSize().background(palette.canvas).padding(32.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
        Text("CongoNet n’est pas disponible", color = palette.ink, fontSize = 22.sp, fontWeight = FontWeight.SemiBold)
        Spacer(Modifier.height(8.dp)); Text("Connectez-vous à un réseau CongoNet pour accéder à cet espace.", color = palette.muted)
        Spacer(Modifier.height(20.dp)); Text("Réessayer", color = Color.White, modifier = Modifier.clip(RoundedCornerShape(22.dp)).background(palette.accent).clickable(onClick = onRetry).padding(horizontal = 20.dp, vertical = 12.dp))
    }
}

@Composable
private fun BrandMark(modifier: Modifier = Modifier) {
    Box(modifier.clip(RoundedCornerShape(12.dp)).background(Color.White), contentAlignment = Alignment.Center) {
        Canvas(Modifier.size(28.dp)) { drawCircle(Color(0xFF151719), size.minDimension * .30f, Offset(size.width * .42f, size.height * .42f), style = Stroke(size.minDimension * .10f)); drawLine(Color(0xFF151719), Offset(size.width * .62f, size.height * .62f), Offset(size.width * .89f, size.height * .89f), size.minDimension * .10f, cap = androidx.compose.ui.graphics.StrokeCap.Round) }
    }
}

@Composable
private fun IconButton(label: String, enabled: Boolean = true, onClick: () -> Unit) {
    val palette = LocalPalette.current
    Box(Modifier.size(36.dp).clip(CircleShape).background(if (enabled) palette.secondary else Color.Transparent).clickable(enabled, onClick = onClick), contentAlignment = Alignment.Center) {
        Text(label, color = if (enabled) palette.ink else palette.muted, fontSize = 18.sp)
    }
}
