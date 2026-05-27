# AI 测试平台 

一个基于 Django 和 AI 驱动的智能化测试资产管理平台，提供测试用例生成、自动化脚本生成、失败分析、风险评估等核心功能。

## 功能特性

### 测试资产管理
- **测试用例管理**：支持用例创建（手工/AI）、编辑、删除和查询
- **自动化脚本管理**：支持脚本创建（手工/AI）、编辑、删除和查询，脚本执行、失败分析或自愈
- **测试数据模板**：支持模板创建、测试数据生成（模版/AI）、编辑、删除和查询
- **缺陷管理**：支持缺陷创建（手工/AI）、编辑、删除和查询

### AI 智能能力
- **测试用例生成**：AI 基于需求描述自动生成测试用例
- **测试用例评审**：AI 自动评审用例质量并给出优化建议
- **失败分析**：AI 基于错误日志自动分析失败原因，提供修复建议
- **脚本生成**：AI 根据测试用例或接口文档自动生成自动化测试脚本
- **数据生成**：AI 根据描述自动生成测试数据
- **缺陷分析**：AI 辅助分析缺陷根因

### 风险评估
- 测试覆盖率分析
- 缺陷风险评估仪表盘
- 测试资产健康度监控

### 知识关联
- 基于 ChromaDB 的向量检索
- 测试资产关联推荐
- 历史案例快速定位

## 技术栈

- **后端框架**: Django
- **数据库**: SQLite
- **向量数据库**: ChromaDB
- **AI 平台**: Dify
- **API 框架**: Django REST Framework
- **前端**: Django Templates + 原生 JavaScript

## 项目结构
ai_qa_platforms/ 
└── qa_platform/ # 核心应用 
├── view/ # 视图模块 
│ ├── analysis_view.py # AI 分析视图 
│ ├── asset_view.py # 资产视图 
│ ├── bug_view.py # 缺陷视图 
│ ├── case_view.py # 用例视图 
│ ├── data_view.py # 数据视图 
│ ├── risk_view.py # 风险视图 
│ └── script_view.py # 脚本视图 
├── services/ # 服务层 
│ ├── asset_manager.py # 资产管理服务 
│ ├── dify_client.py # Dify API 客户端 
│ └── vector_store.py # 向量存储服务 
├── models.py # 数据库模型 
├── templates/ # HTML 模板 
├── urls.py # 应用路由 
└── admin.py # 后台管理
