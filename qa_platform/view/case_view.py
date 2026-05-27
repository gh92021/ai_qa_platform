from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Q
from django.core.paginator import Paginator
import json

from qa_platform.models import (
    TestAsset, TestCase, TestExecution, AIGenerationLog
)
from qa_platform.view.asset_view import _serialize_asset_summary
from qa_platform.services.asset_manager import asset_manager
from qa_platform.services.dify_client import ai_service
from qa_platform.services.vector_store import vector_store

class CaseListView(APIView):
    """用例列表"""
    
    def get(self, request):
        module = request.GET.get('module', '')
        priority = request.GET.get('priority', '')
        case_type = request.GET.get('case_type', '')
        review_status = request.GET.get('review_status', '')
        is_automated = request.GET.get('is_automated', '')
        is_ai_generated = request.GET.get('is_ai_generated', '')
        status = request.GET.get('status', '')
        page = int(request.GET.get('page', 1))
        page_size = int(request.GET.get('page_size', 20))
        order_by = request.GET.get('order_by', '-updated_at')
        
        filters = Q(asset_type='case')
        if module:
            filters &= Q(module__icontains=module)
        if status:
            filters &= Q(status=status)
        else:
            filters &= ~Q(status='archived')
        if is_ai_generated:
            filters &= Q(is_ai_generated=(is_ai_generated == 'true'))
        assets = TestAsset.objects.filter(filters)
        
        case_ids = list(assets.values_list('id', flat=True))
        case_filters = Q(asset_id__in=case_ids)
        if priority:
            case_filters &= Q(priority=priority)
        if case_type:
            case_filters &= Q(case_type=case_type)
        if review_status:
            case_filters &= Q(review_status=review_status)
        if is_automated:
            case_filters &= Q(is_automated=(is_automated == 'true'))
        
        test_cases = TestCase.objects.filter(case_filters).select_related('asset')
        if order_by in ['priority', '-priority', 'review_status', '-review_status']:
            test_cases = test_cases.order_by(order_by)
        elif order_by in ['-updated_at', 'updated_at', 'created_at', '-created_at']:
            field_name = order_by.replace('-', '')
            order_expr = f'-asset__{field_name}' if order_by.startswith('-') else f'asset__{field_name}'
            test_cases = test_cases.order_by(order_expr)
        
        paginator = Paginator(test_cases, page_size)
        page_obj = paginator.get_page(page)
        return Response({
            'results': [_serialize_case_summary(tc) for tc in page_obj],
            'total': paginator.count,
            'page': page,
            'page_size': page_size,
            'total_pages': paginator.num_pages,
        })


class CaseCreateView(APIView):
    """用例创建 - 支持人工和 AI"""
    
    def post(self, request):
        mode = request.data.get('mode', 'manual')
        
        if mode == 'ai':
            return self._ai_create(request)
        elif mode == 'batch_ai':
            return self._batch_ai_create(request)
        else:
            return self._manual_create(request)
    
    def _manual_create(self, request):
        # 人工创建用例
        fields = ['title', 'module', 'steps', 'expected']
        for field in fields:
            if field not in request.data or not request.data[field]:
                return Response({
                    'success': False,
                    'error': f'{field} 是必填字段',
                    'error_type': 'validation_error',
                }, status=400)
        
        steps = request.data['steps']
        if not isinstance(steps, list):
            return Response({'error': 'steps 必须是数组格式'}, status=400)
        
        try:
            test_case = asset_manager.create_test_case(
                title=request.data['title'],
                module=request.data['module'],
                steps=steps,
                expected=request.data['expected'],
                precondition=request.data.get('precondition', ''),
                priority=request.data.get('priority', 'P2'),
                case_type=request.data.get('case_type', 'functional'),
                # created_by=request.user if request.user.is_authenticated else None,
                tags=request.data.get('tags', []),
            )
            
            # 自动关联需求
            requirement_id = request.data.get('requirement_id')
            if requirement_id:
                asset_manager.create_relation(
                    source_id=requirement_id,
                    target_id=str(test_case.asset.id),
                    relation_type='generated_from',
                )
            
            # 自动关联脚本
            script_id = request.data.get('script_id')
            if script_id:
                asset_manager.create_relation(
                    source_id=str(test_case.asset.id),
                    target_id=script_id,
                    relation_type='tested_by',
                )
            
            return Response({
                'success': True,
                'case': _serialize_case_detail(test_case),
            }, status=201)
            
        except Exception as e:
            return Response({
                'success': False,
                'error': str(e),
                'error_type': 'server_error',
            }, status=500)
    
    def _ai_create(self, request):
        # AI 生成用例（单个需求）
        requirement = request.data.get('requirement', '')
        module = request.data.get('module', '')
        if not requirement:
            return Response({'error': '需求描述不能为空'}, status=400)
        
        try:
            # 调用 Dify 生成
            result = ai_service.generate_test_cases(requirement, module)

            outputs = result.get('outputs', {})
            cases_data = _parse_ai_case_output(outputs)
            
            saved_cases = []
            for data in cases_data:
                test_case = asset_manager.create_test_case(
                    title=data.get('title', '未命名用例'),
                    module=module,
                    steps=data.get('steps', []),
                    expected=data.get('expected', data.get('expected', '')),
                    precondition=data.get('precondition', ''),
                    priority=data.get('priority', 'P2'),
                    case_type=data.get('type', data.get('case_type', 'functional')),
                    is_ai_generated=True,
                    ai_log={
                        'conversation_id': result.get('conversation_id'),
                        'requirement': requirement,
                        'generation_type': 'single',
                    },
                    tags=data.get('tags', []),
                )
                saved_cases.append(_serialize_case_detail(test_case))
            
            # 记录 AI 日志
            AIGenerationLog.objects.create(
                request_type='case_generation',
                input_data={'requirement': requirement, 'module': module},
                output_data={'cases_count': len(saved_cases)},
                dify_conversation_id=result.get('conversation_id', ''),
                tokens_used=result.get('usage', 0),
                # created_by=request.user if request.user.is_authenticated else None,
            )
            
            return Response({
                'success': True,
                'cases': saved_cases,
                'total': len(saved_cases),
                'mode': 'ai',
            })
            
        except Exception as e:
            return Response({
                'success': False,
                'error': f'AI 生成失败: {str(e)}',
                'error_type': 'ai_generation_error',
            }, status=500)
    
    def _batch_ai_create(self, request):
        # AI 批量生成用例（多个需求）
        requirements = request.data.get('requirements', [])
        module = request.data.get('module', '')
        if not requirements:
            return Response({'error': '需求列表不能为空'}, status=400)
        
        all_cases = []
        errors = []
        for i, req in enumerate(requirements):
            try:
                result = ai_service.generate_test_cases(
                    req.get('description', ''), 
                    req.get('module', module)
                )
                outputs = result.get('outputs', {})
                cases_data = _parse_ai_case_output(outputs)
                
                for data in cases_data:
                    test_case = asset_manager.create_test_case(
                        title=data.get('title', '未命名用例'),
                        module=req.get('module', module),
                        steps=data.get('steps', []),
                        expected=data.get('expected', ''),
                        precondition=data.get('precondition', ''),
                        priority=data.get('priority', 'P2'),
                        case_type=data.get('type', 'functional'),
                        is_ai_generated=True,
                        ai_log={'requirement_index': i},
                    )
                    all_cases.append(_serialize_case_detail(test_case))
            except Exception as e:
                errors.append({'index': i, 'requirement': req, 'error': str(e)})
        
        return Response({
            'success': len(errors) == 0,
            'cases': all_cases,
            'total': len(all_cases),
            'errors': errors,
            'mode': 'batch_ai',
        })


class CaseDetailView(APIView):
    """用例详情、更新、删除"""
    
    def get(self, request, case_id):
        # 获取用例详情
        detail = asset_manager.get_test_case(case_id)
        if detail:
            relations = asset_manager.get_related_assets(case_id)
            detail['relations'] = relations
            
            try:
                test_case = TestCase.objects.get(asset_id=case_id)
                recent_executions = TestExecution.objects.filter(
                    test_case=test_case
                ).order_by('-run_time')[:10]
                detail['recent_executions'] = [
                    {
                        'id': str(e.id),
                        'status': e.status,
                        'execution_time': e.run_time.isoformat(),
                        'duration_ms': e.duration_ms,
                    }
                    for e in recent_executions
                ]
            except TestCase.DoesNotExist:
                pass
            
            return Response(detail)
        else:
            return Response({'error': '用例不存在'}, status=404)
    
    def put(self, request, case_id):
        # 更新用例
        updates = {}
        allowed_fields = [
            'title', 'module', 'description', 'tags', 'status',
            'precondition', 'steps', 'expected', 'priority', 'case_type',
            'review_status', 'is_automated',
        ]
        
        for field in allowed_fields:
            if field in request.data:
                updates[field] = request.data[field]
        if not updates:
            return Response({'error': '没有需要更新的字段'}, status=400)
        
        test_case = asset_manager.update_test_case(
            case_id=case_id,
            # updated_by=request.user if request.user.is_authenticated else None,
            **updates
        )
        
        if test_case:
            return Response({
                'success': True,
                'case': _serialize_case_detail(test_case),
            })
        else:
            return Response({'error': '用例不存在'}, status=404)
    
    def delete(self, request, case_id):
        # 删除用例
        try:
            asset = TestAsset.objects.get(id=case_id, asset_type='case')
            try:
                vector_store.delete_asset(str(case_id), asset.asset_type)
            except Exception as e:
                print(f"Failed to delete vector record for asset {case_id}: {e}")
            
            asset.status = 'archived'
            # asset.updated_by = request.user if request.user.is_authenticated else None
            asset.save()
            return Response({'success': True, 'message': '用例已归档'})
        except TestAsset.DoesNotExist:
            return Response({'error': '用例不存在'}, status=404)


class CaseReviewView(APIView):
    """用例评审"""
    
    def post(self, request):
        # 执行评审
        mode = request.data.get('mode', 'ai')
        if mode == 'ai':
            return self._ai_review(request)
        elif mode == 'batch':
            return self._batch_review(request)
        else:
            return self._manual_review(request)
    
    def _ai_review(self, request):
        # AI 评审单个用例
        case_id = request.data.get('case_id')
        if not case_id:
            return Response({'error': 'case_id 不能为空'}, status=400)
        try:
            test_case = TestCase.objects.get(asset_id=case_id)
        except TestCase.DoesNotExist:
            return Response({'error': '用例不存在'}, status=404)
        
        review_content = f"""
        用例标题: {test_case.asset.title}
        模块: {test_case.asset.module}
        前置条件: {test_case.precondition}
        步骤: {json.dumps(test_case.steps, ensure_ascii=False)}
        预期结果: {test_case.expected}
        优先级: {test_case.priority}
        """
        
        try:
            result = ai_service.review_test_case(review_content, 'single')
            outputs = result.get('outputs', {})
            #outputs = {'result': {'total_score': 8.6, 'grade': 'A', 'recommendation': '可直接使用', 'dimension_scores': {'completeness': 7, 'coverage': 10, 'clarity': 9}, 'weights': {'completeness': 0.35, 'coverage': 0.35, 'clarity': 0.3}, 'all_issues': [{'type': 'completeness', 'description': '未说明商品数据库中是否存在其他名称相似的商品，可能影响搜索结果排序的验证', 'severity': 'medium'}, {'type': 'completeness', 'description': '步骤2中“点击搜索按钮或按回车键”表述不精确，应明确具体操作（如点击搜索按钮）', 'severity': 'low'}, {'type': 'completeness', 'description': '预期结果未明确搜索不到商品时的处理（如无结果提示），但当前用例仅验证成功场景，可接受', 'severity': 'low'}], 'issue_count': 3, 'critical_count': 0}}
            ai_score = outputs.get('result', {}).get('total_score', None)
            comments = outputs.get('result', {}).get('all_issues', [])
            
            test_case.ai_review_score = ai_score
            test_case.review_comments = comments
            test_case.review_status = 'approved' if ai_score and ai_score >= 7 else 'needs_revision'
            test_case.save()
            
            return Response({
                'success': True,
                'review': {
                    'score': ai_score,
                    'comments': comments,
                    'suggested_status': test_case.review_status,
                    'full_output': outputs,
                }
            })
        except Exception as e:
            return Response({'error': f'AI 评审失败: {str(e)}'}, status=500)
    
    def _batch_review(self, request):
        # 批量 AI 评审
        case_ids = request.data.get('case_ids', [])
        if not case_ids:
            return Response({'error': 'case_ids 不能为空'}, status=400)
        
        results = []
        contents = []
        for case_id in case_ids:
            test_case = TestCase.objects.get(asset_id=case_id)
            contents.append({
                "case_id": case_id,
                "content": f"""
用例标题: {test_case.asset.title}
模块: {test_case.asset.module}
前置条件: {test_case.precondition}
步骤: {json.dumps(test_case.steps, ensure_ascii=False)}
预期结果: {test_case.expected}
优先级: {test_case.priority}
"""
            })
        try:
            result = ai_service.review_test_case(str(contents), 'batch')
            outputs = result.get('outputs', {})
            #outputs = {        "result": {            "total_score": 6.9,            "grade": "C",            "recommendation": "需要评审修改",            "dimension_scores": {                "completeness": 7,                "coverage": 5,                "clarity": 9            },            "weights": {                "completeness": 0.35,                "coverage": 0.35,                "clarity": 0.3            },            "all_issues": [                {                    "type": "completeness",                    "description": "未说明搜索无结果时的默认提示信息（如'未找到相关商品' ）是否已存在",                    "severity": "medium"                },                {                    "type": "completeness",                    "description": "用例2中，选择分类后未说明是否需要再次触发搜索（如点击筛选按钮或自动刷新）",                    "severity": "high"                },                {                    "type": "completeness",                    "description": "用例2预期结果未明确分类筛选是否保持选中状态",                    "severity": "medium"                },                {                    "type": "coverage",                    "description": "未覆盖: 正向场景：搜索有结果时正常展示",                    "severity": "high",                    "suggestion": "输入存在的商品关键词，验证搜索结果正确展示"                },                {                    "type": "coverage",                    "description": "未覆盖: 反向场景：输入特殊字符或超长关键词",                    "severity": "high",                    "suggestion": "输入特殊字符（如@#￥）或超长关键 词（如超过100字符），验证系统处理"                },                {                    "type": "coverage",                    "description": "未覆盖: 反向场景：搜索框为空时点击搜索",                    "severity": "medium",                    "suggestion": "搜索框为空时点击搜索按钮，验证提示或默认行为"                },                {                    "type": "coverage",                    "description": "未覆 盖: 边界场景：关键词长度边界测试",                    "severity": "medium",                    "suggestion": "输入最小长度（1字符）和最大长度（如50字符）的关键词，验证 搜索行为"                },                {                    "type": "coverage",                    "description": "未覆盖: 权限场景：未登录用户搜索",                    "severity": "high",                    "suggestion": "未登录状态下进行搜索，验 证是否允许搜索或跳转登录"                },                {                    "type": "coverage",                    "description": "未覆盖: 数据状态场景：搜索结果分 页及翻页",                    "severity": "medium",                    "suggestion": "搜索返回大量结果时，验证分页加载和翻页功能"                }            ],            "issue_count": 9,            "critical_count": 4        }    }
            
            ''' todo '''
            # ai_score = outputs.get('result', {}).get('total_score', None)
            # comments = outputs.get('result', {}).get('all_issues', [])
            
            # test_case.ai_review_score = ai_score
            # test_case.review_comments = comments
            # test_case.review_status = 'approved' if ai_score and ai_score >= 7 else 'needs_revision'
            # test_case.save()
            
            return Response({
                'success': True,
                'total': len(case_ids),
                'results': outputs,
            })
        except Exception as e:
            results.append({'case_id': case_id, 'error': str(e)})

    
    def _manual_review(self, request):
        # 人工评审
        case_id = request.data.get('case_id')
        review_status = request.data.get('review_status')
        comment = request.data.get('comment', '')
        if not case_id or not review_status:
            return Response({'error': 'case_id 和 review_status 不能为空'}, status=400)
        
        try:
            test_case = TestCase.objects.get(asset_id=case_id)
            test_case.review_status = review_status
            if comment:
                comments = test_case.review_comments or []
                comments.append({
                    'reviewer': request.user.username if request.user.is_authenticated else 'anonymous',
                    'comment': comment,
                    'timestamp': __import__('datetime').datetime.now().isoformat(),
                })
                test_case.review_comments = comments
            
            test_case.save()
            return Response({
                'success': True,
                'case_id': case_id,
                'review_status': review_status,
            })
        except TestCase.DoesNotExist:
            return Response({'error': '用例不存在'}, status=404)


class CaseSearchView(APIView):
    """用例搜索"""
    
    def get(self, request):
        query = request.GET.get('q', '')
        n_results = int(request.GET.get('n', 10))
        if not query:
            return Response({'error': '搜索关键词不能为空'}, status=400)
        
        try:
            results = vector_store.search_similar(query, asset_type='case', n_results=n_results)
        except Exception:
            # 向量搜索失败时回退到关键词搜索
            results = []
        
        enriched = []
        for item in results:
            detail = asset_manager.get_test_case(item['id'])
            if detail:
                detail['similarity_score'] = round(1 - item.get('distance', 0), 4)
                enriched.append(detail)
        
        # 如果向量结果不够，补充关键词搜索
        if len(enriched) < n_results:
            keyword_results = TestAsset.objects.filter(
                asset_type='case',
                status='active',
            ).filter(
                Q(title__icontains=query) | Q(description__icontains=query)
            )[:n_results - len(enriched)]
            
            existing_ids = {r['id'] for r in enriched}
            for asset in keyword_results:
                if str(asset.id) not in existing_ids:
                    detail = asset_manager.get_test_case(str(asset.id))
                    if detail:
                        detail['similarity_score'] = 0.5  # 关键词匹配默认分
                        enriched.append(detail)
        
        return Response({
            'query': query,
            'results': enriched[:n_results],
            'total': len(enriched),
        })

def _serialize_case_summary(test_case):
    # 序列化用例摘要
    asset = test_case.asset
    return {
        'id': str(asset.id),
        'title': asset.title,
        'module': asset.module,
        'priority': test_case.priority,
        'case_type': test_case.case_type,
        'review_status': test_case.review_status,
        'is_automated': test_case.is_automated,
        'is_ai_generated': asset.is_ai_generated,
        'tags': asset.tags,
        'status': asset.status,
        'updated_at': asset.updated_at.isoformat(),
    }

def _serialize_case_detail(test_case):
    # 序列化用例详情
    return {
        **_serialize_asset_summary(test_case.asset),
        **test_case.to_dict(),
    }

def _parse_ai_case_output(outputs):
    # 解析 Dify 生成的用例输出
    import re
    cases_text = outputs.get('text', outputs.get('cases', outputs.get('result', '')))
    if isinstance(cases_text, list):
        return cases_text
    
    if isinstance(cases_text, str):
        json_match = re.search(r'\[.*\]', cases_text, re.DOTALL)
        if json_match:
            try:
                json_str = json_match.group()
                parsed = json.loads(json_str)
                if isinstance(parsed, list):
                    return parsed
            except json.JSONDecodeError:
                pass
        
        obj_match = re.search(r'\{.*\}', cases_text, re.DOTALL)
        if obj_match:
            try:
                parsed = json.loads(obj_match.group())
                if isinstance(parsed, dict):
                    if 'cases' in parsed:
                        return parsed['cases']
                    return [parsed]
            except json.JSONDecodeError:
                pass
    
    return []