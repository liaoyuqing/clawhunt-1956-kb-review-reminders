# 需求快照：【S3-KB-024】会员空间平台 · 文档复审提醒与复审确认接口

## 基本信息
- 单号：1956
- 类别：backend
- 难度：easy
- 单价：5600 分（参考价 7000）
- 托管：funded（5600 分）
- 状态：in_progress
- 截止：2026-12-14T15:59:59
- 指派事件：7141

## 验收标准（AC）

AC1. 1. 冻结时间测试：到期前 14 天与 3 天各提醒一次，不重复
AC2. 2. confirm 后 next_review_at 按类别周期顺延正确（测试）
AC3. 3. offline 未填原因返回 422；非负责人调用返回 403（测试）
AC4. 4. 每次复审写一条审计记录（桩断言）

## 需求原文

【项目背景】客户是一家商务会员空间（约 100 家会员企业），正在从「场地运营方」升级为「产业资源连接平台」（下称「会员空间平台」）：会员数据中台与 CRM、知识库与 SOP 工作台、资源对接与商机流转、招商业务员工作台、微信小程序会员端、官网、管理驾驶舱，以及一组 AI 辅助工具。系统私有化部署在客户自有云账号，数据主权归客户。第一期共 30 周、6 个阶段，拆成 1500 个独立工单，本单是其中之一，由核心团队统一验收、集成。
【统一技术约定】后端 Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16（pgvector）/ Redis；工作台前端 React + TypeScript + TDesign；小程序为微信原生 + TypeScript + TDesign 小程序组件。业务表统一含 id(UUID)、org_id、site_id、created_at、created_by、updated_at、deleted_at（软删除）；金额一律以「分」存整数；配置与密钥只从环境变量读取；不得引入向境外发送数据的第三方 SDK；依赖其他工单的接口时，用接口桩或 mock 先行，并在 README 写明对接点。
【数据与保密】只用虚构的测试数据，不得使用任何真实个人信息或企业信息；交付物中不出现客户名称；本单信息仅用于完成本单。
【交付方式】代码：GitHub 仓库或 PR 链接（私有仓库请邀请审核），附 README（运行与测试方法）和测试结果；设计：Figma 链接或源文件；文档：Markdown、Word 或 PDF。
【所属阶段】Stage iii 业务框架与小程序 · 模块：知识库与带出处问答
【本单范围】每日扫描 next_review_at：到期前 14 天与 3 天各给文档负责人发一次站内提醒（通知接口用桩，不重复发送）；实现 POST /api/kb/documents/{id}/review {action, reason}：confirm（内容仍有效，next_review_at 按类别复审周期顺延）、update（标记待更新，要求随后上传新版本）、offline（必填原因，文档下线）；GET /api/kb/reviews/overdue 供知识管理员查看逾期清单（按负责人、类别筛选）。只有文档负责人与知识管理员可执行复审；每次复审写审计日志。
【交付物】提醒任务、复审接口、逾期清单接口、测试、README
【依赖】S2-AUDIT（审计日志）（可先用接口桩或 mock）

## 工具提示（tool_hints）
{"source":"treg.to","catalog":"https://treg.to","mcp":"https://treg.to/mcp/","needs":[{"need":"Company enrichment","need_key":"j:companies.enrich","status":"ok","tools":[{"id":"companyenrich.companies.enrich.bulk.status","provider":"CompanyEnrich","capability":"companies.enrich.bulk.status","platform":"companies","kind":"utility","usd":0,"unit":"call","ok_rate":1},{"id":"companyenrich.companies.enrich.bulk.start","provider":"CompanyEnrich","capability":"companies.enrich.bulk.start","platform":"c