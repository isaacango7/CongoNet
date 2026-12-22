package com.wanet.search.security

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

data class WanetAccount(
    val subject: String,
    val name: String,
    val email: String,
    val accessToken: String,
    val refreshToken: String,
    val expiresAt: Long,
)

/** Encrypts identity tokens at rest with a non-exportable Android Keystore key. */
class AccountVault(context: Context) {
    private val preferences = context.getSharedPreferences("wanet_search_vault", Context.MODE_PRIVATE)
    private val alias = "wanet-search-account-v1"

    private fun encryptionKey(): SecretKey {
        val keyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (keyStore.getKey(alias, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256).setRandomizedEncryptionRequired(true).build())
        return generator.generateKey()
    }

    private fun encrypt(value: String): String {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, encryptionKey())
        val sealed = cipher.iv + cipher.doFinal(value.toByteArray(Charsets.UTF_8))
        return Base64.encodeToString(sealed, Base64.NO_WRAP)
    }

    private fun decrypt(value: String?): String? = runCatching {
        val sealed = Base64.decode(value, Base64.NO_WRAP)
        val iv = sealed.copyOfRange(0, 12)
        val ciphertext = sealed.copyOfRange(12, sealed.size)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, encryptionKey(), GCMParameterSpec(128, iv))
        String(cipher.doFinal(ciphertext), Charsets.UTF_8)
    }.getOrNull()

    fun savePending(value: JSONObject) { preferences.edit().putString("pending_oidc", encrypt(value.toString())).apply() }
    fun pending(): JSONObject? = decrypt(preferences.getString("pending_oidc", null))?.let { runCatching { JSONObject(it) }.getOrNull() }
    fun clearPending() { preferences.edit().remove("pending_oidc").apply() }

    fun accounts(): List<WanetAccount> = runCatching {
        val data = JSONArray(decrypt(preferences.getString("accounts", null)) ?: "[]")
        (0 until data.length()).map { i ->
            val item = data.getJSONObject(i)
            WanetAccount(item.getString("subject"), item.getString("name"), item.getString("email"), item.getString("access"), item.optString("refresh"), item.getLong("expires"))
        }
    }.getOrDefault(emptyList())

    fun saveAccount(account: WanetAccount) {
        val items = (accounts().filterNot { it.subject == account.subject } + account).takeLast(10)
        val array = JSONArray()
        items.forEach { array.put(JSONObject().put("subject",it.subject).put("name",it.name).put("email",it.email).put("access",it.accessToken).put("refresh",it.refreshToken).put("expires",it.expiresAt)) }
        preferences.edit().putString("accounts", encrypt(array.toString())).apply()
    }

    fun removeAccount(subject: String) = saveAccounts(accounts().filterNot { it.subject == subject })
    fun clearAccounts() { preferences.edit().remove("accounts").apply() }
    private fun saveAccounts(accounts: List<WanetAccount>) {
        val array = JSONArray()
        accounts.forEach { array.put(JSONObject().put("subject",it.subject).put("name",it.name).put("email",it.email).put("access",it.accessToken).put("refresh",it.refreshToken).put("expires",it.expiresAt)) }
        preferences.edit().putString("accounts", encrypt(array.toString())).apply()
    }
}
