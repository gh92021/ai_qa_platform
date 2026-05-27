import requests
import json
from django.conf import settings
from typing import Dict, Any, Generator

class DifyClient:
    
    def __init__(self, api_key: str):
        self.base_url = settings.DIFY_BASE_URL
        self.api_key = api_key
        self.headers = {
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
        }
    
    def run_workflow(self, inputs, user = "test-platform"):
        # 运行 Dify Workflow
        url = f"{self.base_url}/workflows/run"
        payload = {
            "inputs": inputs,
            "response_mode": "blocking",
            "user": user,
        }
        
        response = requests.post(url, headers=self.headers, json=payload, timeout=360)
        response.raise_for_status()
        result = response.json()
        
        return {
            "outputs": result.get("data", {}).get("outputs", {}),
            "conversation_id": result.get("workflow_run_id"),
            "usage": result.get("data", {}).get("total_tokens", 0),
        }
    
    def run_chat_stream(self, query, conversation_id = "", 
                        user = "test-platform"):
        # 运行 Dify Chat(流式模式)
        url = f"{self.base_url}/chat-messages"
        payload = {
            "inputs": {},
            "query": query,
            "response_mode": "streaming",
            "conversation_id": conversation_id,
            "user": user,
        }
        
        response = requests.post(url, headers=self.headers, json=payload, stream=True, timeout=120)
        
        for line in response.iter_lines():
            if line:
                line = line.decode('utf-8')
                if line.startswith('data: '):
                    data = json.loads(line[6:])
                    yield data

class AIService:
    
    def __init__(self):
        self.clients = {
            'case_generation': DifyClient(settings.DIFY_API_KEY_CASE_GEN),
            'case_review': DifyClient(settings.DIFY_API_KEY_CASE_REVIEW),
            'fail_analysis': DifyClient(settings.DIFY_API_KEY_FAIL_ANALYSIS),
            'script_generation': DifyClient(settings.DIFY_API_KEY_SCRIPT_GEN),
            'data_generation': DifyClient(settings.DIFY_API_KEY_DATA_GEN),
            'bug_analysis': DifyClient(settings.DIFY_API_KEY_BUG_ANALYSIS),
        }
    
    def generate_test_cases(self, requirement, module = ""):
        # 生成测试用例
        return self.clients['case_generation'].run_workflow({
            "requirement": requirement,
            "module": module,
        })
    
    def review_test_case(self, case_content, mode):
        # 测试用例评审
        return self.clients['case_review'].run_workflow({
            "case_content": case_content,
            "mode": mode,
            "requirement": "",
        })
    
    def analyze_failure(self, error_log, context = "", 
                        env_info = "", option = "analysis"):
        # 失败分析
        return self.clients['fail_analysis'].run_workflow({
            "error_log": error_log,
            "context": context,
            "env_info": env_info,
            "option": option,
        })
    
    def generate_script(self, desc, script_type, language, framework):
        # 生成测试脚本
        return self.clients['script_generation'].run_workflow({
            "desc": desc,
            "script_type": script_type,
            "language": language,
            "framework": framework,
        })
    
    def generate_test_data(self, data_desc, schema = "", data_format = "json", count = 1):
        # 生成测试数据
        return self.clients['data_generation'].run_workflow({
            "data_desc": data_desc,
            "schema": schema,
            "data_format": data_format,
            "count": count,
        })
    
    def analyze_bug(self, bug_desc, context):
        # 缺陷分析
        return self.clients['bug_analysis'].run_workflow({
            "bug_description": bug_desc,
            "context": context
        })

# 全局单例
ai_service = AIService()