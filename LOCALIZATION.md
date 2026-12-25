# NexAlloy 简体中文汉化与自动同步说明

## 汉化范围

上游 `NexAlloy/NexAlloy` 已自带部分界面中文资源（`values-zh-rCN/xp_strings.xml`、`values-zh-rCN/initialization_strings.xml`），且子模块 `morphe-patches` 和 `piko` 已包含应用内注入设置页面的 `values-zh-rCN` 翻译。

本项目补充完成了以下尚未汉化的内容：

1. **模块功能页面（补丁列表与描述）**：
   - 翻译文件：`app/src/main/assets/nexalloy/i18n/zh-rCN.json`（53 个补丁名称 + 56 个补丁描述，覆盖全部 10 个支持应用）。
   - 加载器：`app/src/main/java/io/github/nexalloy/PatchLocalization.kt`。
   - **兼容策略**：不修改 Kotlin 源码中原始的英文 `patch.name`，确保 SharedPreferences 配置键与上游 100% 兼容，同时降低同步上游时的代码冲突。
   - **双语搜索**：功能页面的搜索框同时支持中文和英文关键词匹配（例如搜索 `广告` 或 `ads` 均可命中）。
2. **运行时弹窗与提示信息**：
   - `InitializationProgress.kt`：初始化进度弹窗显示中文补丁名称。
   - `PatchFailureDialog.kt`：补丁加载失败弹窗同时显示中文与英文补丁名称，便于理解及向上游反馈。
   - `MainHook.kt`、`PatchExecutor.kt`、`Helper.kt`、`UpdateChecker.kt`：补充硬编码英文 Toast 与更新弹窗标题的简体中文提示。

## 自动监测更新与同步工作流

工作流文件：`.github/workflows/sync-upstream.yml`（不改动上游自带工作流，减少合并冲突）。

### 触发方式
- **定时任务**：每 6 小时自动运行一次（`0 */6 * * *`）。
- **手动触发**：在 GitHub 仓库 **Actions → Sync Upstream & Build (ZH) → Run workflow** 中可选择：
  - `force_build`：即使上游无更新也强制构建 APK
  - `auto_translate`：若配置了 `TRANSLATE_API_KEY`，自动翻译新增词条
  - `prune_stale`：清理上游已移除的过期翻译条目

### 执行流程
1. 拉取上游 `https://github.com/NexAlloy/NexAlloy.git` 的 `main` 分支和标签。
2. 若检测到上游新提交，自动执行 `git merge --no-edit upstream/main`：
   - **合并成功**：自动关闭此前打开的冲突追踪 Issue（如有）。
   - **合并冲突**：自动 `git merge --abort`，并创建/更新标题为 `[Auto-Sync] 上游合并冲突` 的 Issue 列出冲突文件。
3. 运行 `python3 scripts/sync_i18n.py` 检查所有补丁名称、描述及 XML 资源：
   - 若配置了 `TRANSLATE_API_KEY`，自动调用 OpenAI 兼容接口翻译新增词条并校验占位符（如 `%1$s`、`%2$d`、`\n`）。
   - 若仍有未汉化词条，自动创建/更新标题为 `[i18n] 发现新增未汉化词条` 的 Issue，全部补齐后自动关闭。
4. 若发生上游更新或翻译变更，提交并推送到 `main`，随后在同一工作流内直接触发 `build` 任务（无需额外 PAT）：
   - 自动初始化子模块并构建 Debug APK。
   - 若配置了签名 Secrets，同时构建已签名 Release APK。
   - 自动创建或更新 `autobuild` Release，上传最新 `NexAlloy-zh-*.apk` 并清理旧版本 APK。

## 部署到 GitHub 的配置步骤

1. 将当前仓库推送到你的 GitHub 仓库（如 Fork 的 `NexAlloy` 或新建仓库）：
   ```bash
   git remote set-url origin https://github.com/<你的用户名>/<你的仓库名>.git
   git push -u origin main
   ```
2. 打开仓库 **Settings → Actions → General → Workflow permissions**，选择 **Read and write permissions** 并保存。
3. （可选）在 **Actions** 页面禁用上游自带的 `Android CI` / `Android Release CI` / `Prepare Release PR`，避免因缺少上游签名密钥导致手动推送时报错。
4. （可选）在 **Settings → Secrets and variables → Actions** 添加以下 Secrets：

| Secret 名称 | 是否必填 | 说明 |
| --- | --- | --- |
| `KEYSTORE` | 可选 | Base64 编码的 `.jks` 签名文件（不填则构建 Debug APK） |
| `KEYSTORE_PASSWORD` | 可选 | Keystore 密码 |
| `KEYSTORE_ALIAS` | 可选 | 签名 Alias |
| `KEYSTORE_ALIAS_PASSWORD` | 可选 | Alias 密码 |
| `TRANSLATE_API_KEY` | 可选 | OpenAI 兼容接口密钥，用于自动翻译上游新增补丁词条 |
| `TRANSLATE_API_URL` | 可选 | 接口地址，默认 `https://api.openai.com/v1/chat/completions`（兼容 DeepSeek、SiliconFlow、OpenRouter 等） |
| `TRANSLATE_MODEL` | 可选 | 模型名称，默认 `gpt-4o-mini` |

## 本地常用命令

```bash
# 检查汉化覆盖率（若有缺失则返回非 0）
python3 scripts/sync_i18n.py --check

# 使用 API 自动翻译新增词条
TRANSLATE_API_KEY=sk-... python3 scripts/sync_i18n.py --translate

# 清理上游已移除的过期翻译条目
python3 scripts/sync_i18n.py --prune
```
