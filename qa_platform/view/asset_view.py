from rest_framework.views import APIView
from rest_framework.response import Response
from django.db.models import Q
from django.core.paginator import Paginator
from qa_platform.models import TestAsset, AssetRelation
from qa_platform.services.asset_manager import asset_manager
from qa_platform.services.vector_store import vector_store

class AssetSearchView(APIView):
    """统一资产搜索 - 支持关键词和向量检索"""
    
    def get(self, request):
        query = request.GET.get('q', '')
        search_type = request.GET.get('type', 'all')
        asset_type = request.GET.get('asset_type', '')
        module = request.GET.get('module', '')
        page = int(request.GET.get('page', 1))
        page_size = int(request.GET.get('page_size', 20))
        
        if search_type == 'vector' and query:
            return self._vector_search(query, asset_type, page, page_size)
        elif search_type == 'keyword' and query:
            return self._keyword_search(query, asset_type, module, page, page_size)
        else:
            return self._list_assets(query, asset_type, module, page, page_size)
    
    def _vector_search(self, query, asset_type, page, page_size):
        # 向量语义检索
        try:
            results = vector_store.search_similar(query, asset_type=asset_type, n_results=50)
        except Exception as e:
            results = []
        
        asset_ids = [r['id'] for r in results]
        assets = TestAsset.objects.filter(id__in=asset_ids).exclude(status='archived')
        id_order = {aid: i for i, aid in enumerate(asset_ids)}
        assets = sorted(assets, key=lambda a: id_order.get(str(a.id), 999))
        
        start = (page - 1) * page_size
        end = start + page_size
        page_assets = assets[start:end]
        
        return Response({
            'query': query,
            'search_type': 'vector',
            'results': [_serialize_asset_summary(a) for a in page_assets],
            'total': len(assets),
            'page': page,
            'page_size': page_size,
            'has_next': end < len(assets),
        })
    
    def _keyword_search(self, query, asset_type, module, page, page_size):
        # 关键词检索
        filters = Q()
        filters &= Q(title__icontains=query) | Q(description__icontains=query)
        filters &= ~Q(status='archived')
        
        if asset_type:
            filters &= Q(asset_type=asset_type)
        if module:
            filters &= Q(module__icontains=module)
        
        queryset = TestAsset.objects.filter(filters).order_by('-updated_at')
        paginator = Paginator(queryset, page_size)
        page_obj = paginator.get_page(page)
        
        return Response({
            'query': query,
            'search_type': 'keyword',
            'results': [_serialize_asset_summary(a) for a in page_obj],
            'total': paginator.count,
            'page': page,
            'page_size': page_size,
            'total_pages': paginator.num_pages,
        })
    
    def _list_assets(self, query, asset_type, module, page, page_size):
        # 列表查询
        filters = Q()
        if query:
            import uuid
            try:
                uuid.UUID(query)
                filters &= Q(id=query)
            except ValueError:
                pass
        
        filters &= ~Q(status='archived')
        if asset_type:
            filters &= Q(asset_type=asset_type)
        if module:
            filters &= Q(module__icontains=module)
        
        queryset = TestAsset.objects.filter(filters).order_by('-updated_at')
        paginator = Paginator(queryset, page_size)
        page_obj = paginator.get_page(page)
        
        return Response({
            'results': [_serialize_asset_summary(a) for a in page_obj],
            'total': paginator.count,
            'page': page,
            'page_size': page_size,
            'total_pages': paginator.num_pages,
        })


class AssetDetailView(APIView):
    """统一资产详情"""
    
    def get(self, request, asset_id):
        try:
            asset = TestAsset.objects.get(id=asset_id)
        except TestAsset.DoesNotExist:
            return Response({'error': '资产不存在'}, status=404)
        
        detail = _serialize_asset_detail(asset)
        relations = asset_manager.get_related_assets(asset_id)
        detail['relations'] = relations
        
        return Response(detail)
    
    def delete(self, request, asset_id):
        try:
            asset = TestAsset.objects.get(id=asset_id)
            try:
                vector_store.delete_asset(str(asset_id), asset.asset_type)
            except Exception as e:
                print(f"Failed to delete vector record for asset {asset_id}: {e}")
            
            asset.status = 'archived'
            # asset.updated_by = request.user if request.user.is_authenticated else None
            asset.save()
            return Response({'success': True, 'message': '已归档'})
        except TestAsset.DoesNotExist:
            return Response({'error': '资产不存在'}, status=404)


class AssetRelationView(APIView):
    """资产关联管理"""
    
    def get(self, request, asset_id):
        # 获取资产的所有关联
        if asset_id:
            relation_type = request.GET.get('relation_type', '')
            direction = request.GET.get('direction', 'both')
            
            relations = asset_manager.get_related_assets(
                asset_id=asset_id,
                relation_type=relation_type if relation_type else None,
                direction=direction,
            )
            
            return Response({
                'asset_id': asset_id,
                'relations': relations,
                'total': len(relations),
            })
        else:
            return Response({'error': 'asset_id is required'}, status=400)
    
    def post(self, request, asset_id=None):
        # 创建关联
        source_id = request.data.get('source_id')
        target_id = request.data.get('target_id')
        relation_type = request.data.get('relation_type', 'related_to')
        
        if asset_id and not source_id:
            source_id = asset_id
        if not source_id or not target_id:
            return Response({'error': 'source_id 和 target_id 不能为空'}, status=400)
        relation = asset_manager.create_relation(source_id, target_id, relation_type)

        if relation:
            return Response({
                'success': True,
                'relation': {
                    'id': str(relation.id),
                    'source_id': str(relation.source.id),
                    'target_id': str(relation.target.id),
                    'relation_type': relation.relation_type,
                }
            }, status=201)
        else:
            return Response({'error': '资产不存在'}, status=404)
        
    def delete(self, request, asset_id=None):
        # 删除关联
        relation_id = request.data.get('relation_id')
        if not relation_id:
            return Response({'error': 'relation_id is required'}, status=400)
        
        try:
            relation = AssetRelation.objects.get(id=relation_id)
            relation.delete()
            return Response({'success': True})
        except AssetRelation.DoesNotExist:
            return Response({'error': '关联不存在'}, status=404)

def _serialize_asset_summary(asset):
    # 序列化资产摘要
    return {
        'id': str(asset.id),
        'asset_type': asset.asset_type,
        'asset_type_display': asset.get_asset_type_display(),
        'title': asset.title,
        'module': asset.module,
        'description': asset.description[:200] if asset.description else '',
        'tags': asset.tags,
        'status': asset.status,
        'version': asset.version,
        'is_ai_generated': asset.is_ai_generated,
        'created_at': asset.created_at.isoformat(),
        'updated_at': asset.updated_at.isoformat(),
        # 'created_by': asset.created_by.username if asset.created_by else None,
    }

def _serialize_asset_detail(asset):
    # 序列化资产详情
    base = _serialize_asset_summary(asset)
    
    specific = asset.get_specific_instance()
    if specific and hasattr(specific, 'to_dict'):
        base.update(specific.to_dict())
    
    return base