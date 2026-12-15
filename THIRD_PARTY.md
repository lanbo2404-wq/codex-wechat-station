# Third-party components / 第三方组件

The full Windows x64 release includes the following upstream software. Their own licenses and activation requirements apply. The repository's MIT license does not replace them.

完整 Windows x64 运行包包含以下上游组件，各自遵循原有许可证及激活要求，本仓库 MIT 许可不覆盖它们。

| Component / 组件 | Source / 来源 | Version / 版本 |
| --- | --- | --- |
| Python + Tcl/Tk | https://www.python.org/downloads/release/python-31210/ | 3.12.10 Windows x64 embeddable + official tcltk.msi files |
| Codex CLI | https://github.com/openai/codex/releases/tag/rust-v0.177.4 | 0.177.4 Windows x64 package |
| Python dependencies | https://pypi.org/ and requirements.txt | Exact top-level requirements, with installed dependency metadata in runtime/python/Lib/site-packages |

The Python runtime includes `LICENSE.txt`. Codex includes its upstream `LICENSE`. Installed Python distributions retain their `.dist-info` metadata and included license files. wxauto4 does not declare a license in the downloaded wheel's metadata. Its upstream terms and any activation requirements must be checked before redistribution or use. No activation, account or API credentials are bundled.

Python 运行环境保留 `LICENSE.txt`，Codex 保留上游 `LICENSE`，依赖保留 `.dist-info` 元数据及随包许可。下载到的 wxauto4 wheel 未在元数据中声明许可，二次分发或使用前应核对其上游条款及激活要求。运行包不附带激活码、账号或 API 凭据。

The project does not bundle WeChat. Obtain it from its official publisher and log in yourself.

项目不附带微信客户端，须从其官方渠道安装并自行登录。
