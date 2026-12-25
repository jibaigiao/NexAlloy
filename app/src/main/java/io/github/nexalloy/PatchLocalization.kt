package io.github.nexalloy

import android.content.Context
import org.json.JSONObject
import java.util.Locale

internal object PatchLocalization {
    private const val ASSET_ZH_CN = "nexalloy/i18n/zh-rCN.json"

    private data class TranslationTable(
        val names: Map<String, String>,
        val descriptions: Map<String, String>,
    )

    @Volatile
    private var cachedTable: TranslationTable? = null

    fun isSimplifiedChinese(context: Context? = null): Boolean {
        val locale = context?.resources?.configuration?.locales?.takeIf { !it.isEmpty }?.get(0)
            ?: Locale.getDefault()
        if (locale.language != "zh") return false
        if (locale.script.equals("Hant", ignoreCase = true)) return false
        val country = locale.country.uppercase(Locale.ROOT)
        return country != "TW" && country != "HK" && country != "MO"
    }

    private fun loadTable(context: Context): TranslationTable {
        cachedTable?.let { return it }
        return synchronized(this) {
            cachedTable?.let { return it }
            val loaded = runCatching {
                context.assets.open(ASSET_ZH_CN).bufferedReader(Charsets.UTF_8).use { reader ->
                    val root = JSONObject(reader.readText())
                    TranslationTable(
                        names = root.optJSONObject("names").toStringMap(),
                        descriptions = root.optJSONObject("descriptions").toStringMap(),
                    )
                }
            }.getOrDefault(TranslationTable(emptyMap(), emptyMap()))
            // Only cache non-empty table so a failed read before addModuleAssets() can retry later.
            if (loaded.names.isNotEmpty() || loaded.descriptions.isNotEmpty()) {
                cachedTable = loaded
            }
            loaded
        }
    }

    private fun JSONObject?.toStringMap(): Map<String, String> {
        if (this == null) return emptyMap()
        val result = HashMap<String, String>(length())
        val keys = keys()
        while (keys.hasNext()) {
            val key = keys.next()
            val value = optString(key)
            if (value.isNotEmpty()) result[key] = value
        }
        return result
    }

    fun patchName(context: Context, name: String): String {
        if (name.isBlank() || !isSimplifiedChinese(context)) return name
        return loadTable(context).names[name] ?: name
    }

    fun patchDescription(context: Context, description: String): String {
        if (description.isBlank() || !isSimplifiedChinese(context)) return description
        return loadTable(context).descriptions[description] ?: description
    }

    fun localized(
        context: Context?,
        zh: String,
        en: String,
    ): String = if (isSimplifiedChinese(context)) zh else en
}
