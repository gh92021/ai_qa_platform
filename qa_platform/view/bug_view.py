from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Q
from django.core.paginator import Paginator
import json
from qa_platform.models import TestAsset, TestCase, Bug, AssetRelation
from qa_platform.services.asset_manager import asset_manager
from qa_platform.services.dify_client import ai_service
from qa_platform.view.asset_view import _serialize_asset_summary
from qa_platform.services.vector_store import vector_store


class BugListView(APIView):
    """缺陷列表"""
    
    def get(self, request):
        severity = request.GET.get('severity', '')
        bug_status = request.GET.get('status', '')
        module = request.GET.get('module', '')
        title = request.GET.get('q', '')
        # assigned_to = request.GET.get('assigned_to', '')
        page = int(request.GET.get('page', 1))
        page_size = int(request.GET.get('page_size', 20))
        
        filters = Q(asset_type='bug')
        if module:
            filters &= Q(module__icontains=module)
        if title:
            try:
                results = vector_store.search_similar(title, asset_type='bug', n_results=50)
            except Exception as e:
                results = []
            asset_ids = [r['id'] for r in results]
            filters &= Q(id__in=asset_ids)
        filters &= ~Q(status='archived')
        
        assets = TestAsset.objects.filter(filters)
        bug_ids = list(assets.values_list('id', flat=True))
        
        bug_filters = Q(asset_id__in=bug_ids)
        if severity:
            bug_filters &= Q(severity=severity)
        if bug_status:
            bug_filters &= Q(bug_status=bug_status)
        # if assigned_to:
        #     bug_filters &= Q(assigned_to__username=assigned_to)
        
        bugs = Bug.objects.filter(bug_filters).select_related('asset') #, 'assigned_to')
        
        if title and asset_ids:
            id_order = {aid: i for i, aid in enumerate(asset_ids)}
            bugs = sorted(bugs, key=lambda b: id_order.get(str(b.asset_id), 999))
        else:
            bugs = bugs.order_by('-asset__updated_at')
        
        paginator = Paginator(bugs, page_size)
        page_obj = paginator.get_page(page)
        
        return Response({
            'results': [_serialize_bug_summary(b) for b in page_obj],
            'total': paginator.count,
            'page': page,
            'page_size': page_size,
            'total_pages': paginator.num_pages,
        })


class BugCreateView(APIView):
    """缺陷创建"""
    
    def post(self, request):
        required_fields = ['title', 'module', 'severity', 'reproduction_steps', 'actual']
        for field in required_fields:
            if field not in request.data:
                return Response({'error': f'{field} 是必填字段'}, status=400)
        
        try:
            bug = asset_manager.create_bug(
                title=request.data['title'],
                module=request.data['module'],
                severity=request.data['severity'],
                reproduction_steps=request.data['reproduction_steps'],
                actual=request.data['actual'],
                expected=request.data.get('expected', ''),
                # created_by=request.user if request.user.is_authenticated else None,
                env_info=request.data.get('env_info', {}),
            )
            
            # 关联脚本或用例
            script_id = request.data.get('script_id')
            case_id = request.data.get('case_id')
            if script_id:
                asset_manager.create_relation(
                    source_id=str(bug.asset.id),
                    target_id=script_id,
                    relation_type='related_to',
                )
            if case_id:
                asset_manager.create_relation(
                    source_id=str(bug.asset.id),
                    target_id=case_id,
                    relation_type='related_to',
                )
            
            return Response({
                'success': True,
                'bug': _serialize_bug_detail(bug),
            }, status=201)
        except Exception as e:
            return Response({'error': str(e)}, status=500)


class BugDetailView(APIView):
    """缺陷详情"""
    
    def get(self, request, bug_id):
        try:
            bug = Bug.objects.get(asset_id=bug_id)
            detail = _serialize_bug_detail(bug)
            relations = asset_manager.get_related_assets(bug_id)
            detail['relations'] = relations
            detail['case_id'], detail['script_id'] = self._get_related_ids(bug_id, relations)
            return Response(detail)
        except Bug.DoesNotExist:
            return Response({'error': '缺陷不存在'}, status=404)
    
    def put(self, request, bug_id):
        try:
            bug = Bug.objects.get(asset_id=bug_id)
        
            updates = {}
            allowed_fields = ['severity', 'bug_status', 'severity', 'reproduction_steps', 'title', 'module',
                            'actual', 'expected', 'env_info', 'root_cause', 'bug_category']
            for field in allowed_fields:
                if field in request.data:
                    updates[field] = request.data[field]

            bug = asset_manager.update_bug(
                bug=bug,
                # updated_by=request.user if request.user.is_authenticated else None,
                **updates
            )

            # if 'assigned_to_username' in request.data:
            #     from django.contrib.auth.models import User
            #     try:
            #         user = User.objects.get(username=request.data['assigned_to_username'])
            #         bug.assigned_to = user
            #     except User.DoesNotExist:
            #         pass
            
            case_id = request.data.get('case_id', '').strip()
            script_id = request.data.get('script_id', '').strip()
            AssetRelation.objects.filter(
                source_id=str(bug.asset.id),
                relation_type='related_to'
            ).delete()
        
            self._update_relation(bug.asset.id, case_id, 'related_to')
            self._update_relation(bug.asset.id, script_id, 'related_to')
            
            detail = _serialize_bug_detail(bug)
            detail['case_id'] = case_id
            detail['script_id'] = script_id

            return Response({
                'success': True,
                'bug': _serialize_bug_detail(bug),
            })
        except Bug.DoesNotExist:
            return Response({'error': '缺陷不存在'}, status=404)

    def _update_relation(self, source_id, target_id, relation_type):
        # 更新资产关联关系
        if target_id:
            try:
                source_id_str = str(source_id)
                asset_manager.create_relation(
                    source_id=source_id_str,
                    target_id=target_id,
                    relation_type=relation_type,
                )
            except TestAsset.DoesNotExist:
                pass
    def _get_related_ids(self, bug_id, relations):
        case_id = ''
        script_id = ''
        
        try:
            for rel in relations:
                if rel.get('target', {}).get('asset_type') == 'case': 
                    case_id = str(rel['target']['id'])
                if rel.get('source', {}).get('asset_type') == 'case':
                    case_id = str(rel['source']['id'])
                if rel.get('target', {}).get('asset_type') == 'script':
                    script_id = str(rel['target']['id'])
                if rel.get('source', {}).get('asset_type') == 'script':
                    script_id = str(rel['source']['id'])
        except TestAsset.DoesNotExist:
            pass
        
        return case_id, script_id


class BugAnalysisView(APIView):
    """缺陷 AI 解析"""
    
    def post(self, request):
        bug_description = request.data.get('bug_description', '')
        if not bug_description:
            return Response({'error': 'bug_description 不能为空'}, status=400)
            
        script_id = request.data.get('script_id')
        case_id = request.data.get('case_id')
        script_content = ''
        case_content = ''
        asset = None
        if script_id:
            try:
                asset = TestAsset.objects.get(id=script_id)
                script_content = asset.script.script_content
            except TestAsset.DoesNotExist:
                pass

        if case_id:
            try:
                asset = TestAsset.objects.get(id=case_id)
                case = asset.case
                case_content = f"{asset.title} {case.precondition} {' '.join(s.get('action', '') for s in case.steps)} {case.expected}"
            except TestAsset.DoesNotExist:
                pass

        context = f"""测试用例：
{case_content}
测试脚本：
{script_content}
        """
        
        try:
            result = ai_service.analyze_bug(bug_description, context)
            outputs = result.get('outputs', {}).get('result', {})

            analysis = {
                'title': outputs.get('title', ''),
                'root_cause_suggestion': outputs.get('root_cause_suggestion', ''),
                'severity': outputs.get('severity', ''),
                'reproduction_steps': outputs.get('reproduction_steps', []),
                'actual': outputs.get('actual', ''),
                'expected': outputs.get('expected', ''),
                'category': outputs.get('category', ''),
                'raw_output': outputs,
            }

            bug = asset_manager.create_bug(
                title=analysis.get('title', ''),
                module=asset.module if asset else '',
                severity=analysis.get('severity', ''),
                reproduction_steps=analysis.get('reproduction_steps', []),
                actual=analysis.get('actual', ''),
                expected=analysis.get('expected', ''),
                env_info={},
                is_ai_generated=True,
            )
            
            if bug:
                bug.ai_analysis = analysis
                bug.bug_category = analysis.get('category', '')
                bug.root_cause = analysis.get('root_cause_suggestion', '')
                bug.save()
            
            if script_id:
                asset_manager.create_relation(
                    source_id=str(bug.asset.id),
                    target_id=script_id,
                    relation_type='related_to',
                )
            
            if case_id:
                asset_manager.create_relation(
                    source_id=str(bug.asset.id),
                    target_id=case_id,
                    relation_type='related_to',
                )
            
            return Response({
                'success': True,
                'analysis': analysis,
            })
        except Exception as e:
            return Response({'error': f'AI 解析失败: {str(e)}'}, status=500)

def _serialize_bug_summary(bug):
    # 序列化缺陷摘要
    asset = bug.asset
    return {
        'id': str(asset.id),
        'title': asset.title,
        'module': asset.module,
        'severity': bug.severity,
        'bug_status': bug.bug_status,
        # 'assigned_to': bug.assigned_to.username if bug.assigned_to else None,
        'updated_at': asset.updated_at.isoformat(),
    }


def _serialize_bug_detail(bug):
    # 序列化缺陷详情
    return {
        **_serialize_asset_summary(bug.asset),
        **bug.to_dict(),
    }