from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Q
from django.core.paginator import Paginator
import json

from qa_platform.models import (
    TestAsset, TestCase, AutomationScript, TestDataTemplate,
    Bug, Requirement, AssetRelation, TestExecution, AIGenerationLog
)
from qa_platform.services.asset_manager import asset_manager
from qa_platform.services.dify_client import ai_service
from qa_platform.services.vector_store import vector_store


class DataGenerateView(APIView):
    """测试数据生成"""
    
    def post(self, request):
        mode = request.data.get('mode', 'ai')
        if mode == 'template':
            return self._generate_from_template(request)
        else:
            return self._ai_generate(request)
    
    def _ai_generate(self, request):
        """AI 生成测试数据"""
        requirement = request.data.get('data_requirement', '')
        schema = request.data.get('schema', '')
        count = request.data.get('count', 1)
        data_format = request.data.get('data_format', 'json')
        
        if not requirement:
            return Response({'error': '数据需求描述不能为空'}, status=400)
        
        try:
            result = ai_service.generate_test_data(requirement, str(schema), data_format, count)
            #result = {'text': '{\n  "data": {\n    "a":["b","c"], "user": [\n      {\n        "username": "user1",\n        "phone": "13812345678",\n        "email": "user1@example.com",\n        "age": 28,\n        "address": "北京市朝阳区"\n      },\n      {\n        "username": "user2",\n        "phone": "13987654321",\n        "email": "user2@test.org",\n        "age": 35,\n        "address": "上海市浦东新区"\n      },\n      {\n        "username": "user3",\n        "phone": "15011112222",\n        "email": null,\n        "age": 42,\n        "address": "广州市天河区"\n      },\n      {\n        "username": "user4",\n        "phone": "18612345678",\n        "email": "user4@mail.com",\n        "age": 18,\n        "address": "深圳市南山区"\n      },\n      {\n        "username": "user5",\n        "phone": "13700001111",\n        "email": "user5@domain.cn",\n        "age": 65,\n        "address": "杭州市西湖区"\n      },\n      {\n        "username": "user6",\n        "phone": "13512345678",\n        "email": "user6@company.net",\n        "age": 17,\n        "address": "成都市武侯区"\n      },\n      {\n        "username": "user7",\n        "phone": "14000000000",\n        "email": "user7@test.com",\n        "age": 66,\n        "address": "武汉市洪山区"\n      },\n      {\n        "username": "user8",\n        "phone": "1234567890",\n        "email": "user8@example.com",\n        "age": 25,\n        "address": "南京市鼓楼区"\n      },\n      {\n        "username": "user9",\n        "phone": "1a34567890",\n        "email": "notanemail",\n        "age": 30,\n        "address": "重庆市渝中区"\n      },\n      {\n        "username": "user10",\n        "phone": "13800000000",\n        "email": "user10@example.com",\n        "age": 45,\n        "address": "西安市雁塔区"\n      }\n    ]\n  }\n}'}
            outputs = result.get('text', {})

            try:
                out = json.loads(outputs)
            except json.JSONDecodeError:
                out = {}
            generated_data = out.get('data', out.get('generated_data', []))
            
            # 可选：保存为数据模板
            save_as_template = request.data.get('save_as_template', False)
            saved_template = None
            if save_as_template:
                title = request.data.get('title', '')
                if not title:
                    title = f"数据模板_{requirement[:30]}"
                try:
                    schema = json.loads(schema)
                except json.JSONDecodeError:
                    schema = {}
                template = asset_manager.create_data_template(
                    title=title,
                    module=requirement[:10],
                    schema=schema,
                    rules={'requirement': requirement},
                    is_ai_generated=True,
                )
                saved_template = {'id': str(template.asset.id), 'title': template.asset.title}
            
            return Response({
                'success': True,
                'data': generated_data,
                # 'count': len(generated_data) if isinstance(generated_data, list) else 1,
                'saved_template': saved_template,
                'raw_output': outputs,
            })
        except Exception as e:
            return Response({'error': f'数据生成失败: {str(e)}'}, status=500)
    
    def _generate_from_template(self, request):
        # 从模板生成数据
        template_id = request.data.get('template_id')
        count = request.data.get('count', 1)
        
        if not template_id:
            return Response({'error': 'template_id 不能为空'}, status=400)
        
        try:
            asset = TestAsset.objects.get(id=template_id, asset_type='data_template')
            template = asset.data_template
            data = _gen_data_from_template(template, count=count)
            
            return Response({
                'success': True,
                'data': data,
                'template_id': template_id,
            })
        except TestAsset.DoesNotExist:
            return Response({'error': '数据模板不存在'}, status=404)


class DataTemplateCreateView(APIView):
    """数据模板创建"""
    
    def post(self, request):
        fields = ['title', 'module', 'schema']
        for field in fields:
            if field not in request.data:
                return Response({'error': f'{field} 是必填字段'}, status=400)
        
        try:
            template = asset_manager.create_data_template(
                title=request.data['title'],
                module=request.data['module'],
                schema=request.data['schema'],
                rules=request.data['rules'],
                data_format=request.data.get('data_format', 'json'),
                # created_by=request.user if request.user.is_authenticated else None,
            )
            
            return Response({
                'success': True,
                'template': {
                    'id': str(template.asset.id),
                    'title': template.asset.title,
                    'data_format': template.data_format,
                }
            }, status=201)
        except Exception as e:
            return Response({'error': str(e)}, status=500)


class DataTemplateUpdateView(APIView):
    """数据模板更新"""
    
    def put(self, request, template_id):
        try:
            asset = TestAsset.objects.get(id=template_id, asset_type='data_template')
            template = asset.data_template
            
            if 'title' in request.data:
                asset.title = request.data['title']
            if 'module' in request.data:
                asset.module = request.data['module']
                asset.save()

            if 'schema' in request.data:
                template.schema = request.data['schema']
            if 'rules' in request.data:
                template.rules = request.data['rules']
            if 'data_format' in request.data:
                template.data_format = request.data['data_format']
            template.save()
            
            return Response({
                'success': True,
                'template': {
                    'id': str(template.asset.id),
                    'title': template.asset.title,
                    'module': template.asset.module,
                    'data_format': template.data_format,
                }
            })
        except TestAsset.DoesNotExist:
            return Response({'error': '数据模板不存在'}, status=404)
        except Exception as e:
            return Response({'error': str(e)}, status=500)


def _gen_data_from_template(template, count=None):
    # 基于模板规则生成数据
    import random
    import string
    from datetime import datetime, timedelta
    
    schema = template.schema
    rules = template.rules or {}
    gen_count = count if count is not None else (template.gen_count or 1)
    
    result = []
    for _ in range(gen_count):
        record = {}
        for field_name, field_def in schema.items():
            field_type = field_def.get('type', 'string')
            field_rule = rules.get(field_name, {})
            
            if field_type == 'string':
                length = field_def.get('length', 10)
                if field_rule.get('pattern'):
                    import re
                    pattern = field_rule['pattern']
                    if 'email' in pattern.lower():
                        record[field_name] = f"user_{random.randint(1,9999)}@{random.choice(['gmail.com', 'example.com', 'company.com'])}"
                    elif 'phone' in pattern.lower() or 'tel' in pattern.lower():
                        record[field_name] = f"+86-{random.randint(13000000000, 18999999999)}"
                    else:
                        record[field_name] = ''.join(random.choices(string.ascii_letters + string.digits, k=length))
                elif field_rule.get('prefix'):
                    record[field_name] = field_rule['prefix'] + ''.join(random.choices(string.ascii_letters + string.digits, k=length-len(field_rule['prefix'])))
                else:
                    if 'preset_values' in field_def and field_def['preset_values']:
                        record[field_name] = random.choice(field_def['preset_values'])
                    else:
                        record[field_name] = ''.join(
                            random.choices(string.ascii_letters + string.digits, k=length)
                        )
                        
            elif field_type == 'integer':
                min_val = field_def.get('min', field_rule.get('min', 0))
                max_val = field_def.get('max', field_rule.get('max', 100))
                
                if 'range' in field_rule:
                    min_val = field_rule['range'].get('min', min_val)
                    max_val = field_rule['range'].get('max', max_val)
                if 'distribution' in field_rule:
                    if field_rule['distribution'] == 'uniform':
                        record[field_name] = random.randint(min_val, max_val)
                    elif field_rule['distribution'] == 'normal':
                        record[field_name] = round(random.gauss((min_val + max_val) / 2, (max_val - min_val) / 4), 2)
                
                record[field_name] = random.randint(min_val, max_val)
                
            elif field_type == 'float':
                min_val = field_def.get('min', field_rule.get('min', 0.0))
                max_val = field_def.get('max', field_rule.get('max', 100.0))
                
                if 'range' in field_rule:
                    min_val = field_rule['range'].get('min', min_val)
                    max_val = field_rule['range'].get('max', max_val)
                if 'distribution' in field_rule:
                    if field_rule['distribution'] == 'uniform':
                        record[field_name] = round(random.uniform(min_val, max_val), precision)
                    elif field_rule['distribution'] == 'normal':
                        record[field_name] = round(random.gauss((min_val + max_val) / 2, (max_val - min_val) / 4), precision)
                
                precision = field_def.get('precision', 2)
                record[field_name] = round(random.uniform(min_val, max_val), precision)
                
            elif field_type == 'boolean':
                # 布尔值可以按照规则中的概率生成
                true_probability = field_rule.get('true_probability', 0.5)
                record[field_name] = random.random() < true_probability
                
            elif field_type == 'date':
                start_date = field_rule.get('start_date', '2020-01-01')
                end_date = field_rule.get('end_date', '2024-12-31')
                
                try:
                    start = datetime.strptime(start_date, '%Y-%m-%d')
                    end = datetime.strptime(end_date, '%Y-%m-%d')
                    time_between = end - start
                    days_between = time_between.days
                    random_days = random.randrange(days_between)
                    random_date = start + timedelta(days=random_days)
                    record[field_name] = random_date.strftime('%Y-%m-%d')
                except:
                    record[field_name] = datetime.now().strftime('%Y-%m-%d')
                    
            elif field_type == 'datetime':
                start_date = field_rule.get('start_date', '2020-01-01')
                end_date = field_rule.get('end_date', '2024-12-31')
                
                try:
                    start = datetime.strptime(start_date, '%Y-%m-%d')
                    end = datetime.strptime(end_date, '%Y-%m-%d')
                    time_between = end - start
                    days_between = time_between.days
                    random_days = random.randrange(days_between)
                    random_datetime = start + timedelta(days=random_days)

                    random_datetime = random_datetime.replace(
                        hour=random.randint(0, 23),
                        minute=random.randint(0, 59),
                        second=random.randint(0, 59)
                    )
                    record[field_name] = random_datetime.strftime('%Y-%m-%d %H:%M:%S')
                except:
                    record[field_name] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    
            elif field_type == 'email':
                if 'domains' in field_rule:
                    domain = random.choice(field_rule['domains'])
                else:
                    domains = ['gmail.com', 'yahoo.com', 'hotmail.com', 'company.com', 'example.com']
                    domain = random.choice(domains)
                
                if 'prefix_pattern' in field_rule:
                    prefix = field_rule['prefix_pattern'].replace('{random}', str(random.randint(1, 9999)))
                else:
                    prefix = f"user_{random.randint(1, 9999)}"
                
                record[field_name] = f"{prefix}@{domain}"
                
            elif field_type == 'phone':
                if 'country_code' in field_rule:
                    country_code = field_rule['country_code']
                else:
                    country_code = ''
                
                if 'formats' in field_rule:
                    phone_format = random.choice(field_rule['formats'])
                    phone_number = phone_format.replace('{random}', str(random.randint(100000000, 999999999)))
                else:
                    phone_number = f"{random.randint(13000000000, 18999999999)}"
                
                record[field_name] = f"{country_code}-{phone_number}" if country_code else phone_number
                
            elif field_type == 'enum':
                values = field_def.get('values', [])
                if not values and 'options' in field_rule:
                    values = field_rule['options']
                
                if values:
                    record[field_name] = random.choice(values)
                else:
                    record[field_name] = ''
                    
            elif field_type == 'array':
                array_length = field_rule.get('length', field_def.get('length', 3))
                item_type = field_def.get('item_type', 'string')
                
                array_items = []
                for _ in range(array_length):
                    # 递归生成数组元素
                    temp_field_def = {'type': item_type}
                    if 'item_schema' in field_def:
                        temp_field_def.update(field_def['item_schema'])
                    
                    temp_rules = {}
                    if 'item_rules' in field_rule:
                        temp_rules = field_rule['item_rules']
                    temp_template = type('TempTemplate', (), {
                        'schema': {'item': temp_field_def},
                        'rules': {'item': temp_rules}
                    })()
                    
                    item_value = _gen_data_from_template(temp_template, count=1)[0]['item']
                    array_items.append(item_value)
                
                record[field_name] = array_items
                
            elif field_type == 'object':
                # 对象类型，嵌套结构
                if 'nested_schema' in field_def:
                    nested_template = type('NestedTemplate', (), {
                        'schema': field_def['nested_schema'],
                        'rules': field_rule.get('nested_rules', {})
                    })()
                    
                    nested_data = _gen_data_from_template(nested_template, count=1)[0]
                    record[field_name] = nested_data
                    
            else:
                if 'default' in field_def:
                    record[field_name] = field_def['default']
                elif 'values' in field_def:
                    record[field_name] = random.choice(field_def['values'])
                else:
                    record[field_name] = f"default_{field_name}_{random.randint(1, 100)}"
        
        result.append(record)
    
    return result