# 第三方许可与声明

本仓库提供拾光的源码、依赖清单和示例截图。根目录的 [MIT 许可证](LICENSE) 适用于本项目原创部分。以下组件由各自的作者和贡献者维护，适用各自的许可证。

## 浏览器端

依赖版本以 [pnpm 锁文件](pnpm-lock.yaml) 为准。截图中的图标来自 Lucide，统计图由 ECharts 渲染。

| 组件 | 许可和版权声明 |
| --- | --- |
| Vue | [MIT](docs/licenses/vue.txt) |
| Vue Router | [MIT](docs/licenses/vue-router.txt) |
| Pinia | [MIT](docs/licenses/pinia.txt) |
| idb | [ISC](docs/licenses/idb.txt) |
| Lucide Vue Next | [ISC，包括源自 Feather 的 MIT 声明](docs/licenses/lucide-vue-next.txt) |
| Apache ECharts | [Apache-2.0](docs/licenses/echarts.txt) · [NOTICE](docs/licenses/echarts-NOTICE.txt) · [D3 声明](docs/licenses/echarts-d3.txt) |

## 服务端

本机安装使用 [SQLite 版依赖清单](backend/requirements-local.txt)。可选的 PostgreSQL 环境使用[完整依赖清单](backend/requirements.txt)，开发工具见[开发依赖](backend/requirements-dev.txt)。

| 直接依赖 | 上游许可 |
| --- | --- |
| FastAPI、SQLAlchemy、Alembic、argon2-cffi、openpyxl | MIT |
| Uvicorn、pypdf | BSD-3-Clause |
| python-multipart | Apache-2.0 |
| psycopg、psycopg-binary（可选 PostgreSQL） | [LGPL-3.0-only](https://github.com/psycopg/psycopg/blob/master/LICENSE.txt) |

本机识别通过系统提供的 Vision 和 PDFKit 工作。可选 DeepSeek 接口由用户自行配置，本仓库没有附带模型权重、密钥或云服务使用额度。

## 再分发

若发布编译后的网页、安装包或容器镜像，请根据实际打包版本核对直接依赖、传递依赖、运行时及随附二进制文件的许可要求。保留适用的版权、许可文本和 NOTICE，并按相应许可处理源码提供等事宜。上述清单记录主要直接依赖，不覆盖所有可能的构建产物。
