from typing import Dict, Any, Optional, List
from django.db import transaction
from django.contrib.auth.models import User
from ..models import (
    TestAsset, TestCase, AutomationScript, TestDataTemplate,
    Bug, Requirement, AssetRelation, AIGenerationLog
)
from .vector_store import vector_store
from django.db.models import Q


class AssetManager:

    @staticmethod
    def _create_base_asset(
        asset_type,
        title,
        module,
        # created_by,
        is_ai_generated = False,
        **kwargs
    ):
        # 创建基表记录
        return TestAsset.objects.create(
            asset_type=asset_type,
            title=title,
            module=module,
            # created_by=created_by,
            # updated_by=created_by,
            is_ai_generated=is_ai_generated,
            **{k: v for k, v in kwargs.items() 
               if k in ['description', 'tags', 'status', 'ai_generation_log']}
        )
    
    @staticmethod
    def _index_to_vector(asset, content, metadata = None):
        try:
            vector_store.add_asset(
                asset_id=str(asset.id),
                asset_type=asset.asset_type,
                content=content,
                metadata=metadata or {}
            )
            asset.embedding_id = str(asset.id)
            asset.save(update_fields=['embedding_id'])
        except Exception as e:
            print(f"Vector indexing failed: {e}")
    

    @staticmethod
    @transaction.atomic
    def create_test_case(
        title,
        module,
        steps,
        expected,
        precondition = '',
        priority = 'P2',
        case_type = 'functional',
        # created_by,
        is_ai_generated = False,
        ai_log = None,
        tags = None,
    ):
        # 创建测试用例（人工或AI）
        asset = AssetManager._create_base_asset(
            asset_type='case',
            title=title,
            module=module,
            # created_by=created_by,
            is_ai_generated=is_ai_generated,
            tags=tags or [],
            ai_generation_log=ai_log or {},
        )
        test_case = TestCase.objects.create(
            asset=asset,
            precondition=precondition,
            steps=steps,
            expected=expected,
            priority=priority,
            case_type=case_type,
        )
        
        vector_text = f"{title} {precondition} {' '.join(s.get('action', '') for s in steps)} {expected}"
        AssetManager._index_to_vector(asset, vector_text, {
            'module': module,
            'priority': priority,
            'case_type': case_type,
        })
        
        return test_case
    
    @staticmethod
    @transaction.atomic
    def update_test_case(
        case_id, updated_by = None, **updates):
        # 更新测试用例
        try:
            asset = TestAsset.objects.get(id=case_id, asset_type='case')
            test_case = asset.case
        except TestAsset.DoesNotExist:
            return None
        
        base_fields = ['title', 'module', 'description', 'tags', 'status']
        for field in base_fields:
            if field in updates:
                setattr(asset, field, updates[field])
        asset.updated_by = updated_by
        asset.version += 1
        asset.save()
        
        fields = ['precondition', 'steps', 'expected', 'priority', 'case_type']
        for field in fields:
            if field in updates:
                setattr(test_case, field, updates[field])
        test_case.save()
        
        vector_text = f"{asset.title} {test_case.precondition} {' '.join(s.get('action', '') for s in test_case.steps)} {test_case.expected}"
        AssetManager._index_to_vector(asset, vector_text, {
            'module': asset.module,
            'priority': test_case.priority,
            'case_type': test_case.case_type,
        })
        
        return test_case
    
    @staticmethod
    def get_test_case(case_id):
        # 获取用例详情
        try:
            asset = TestAsset.objects.get(id=case_id, asset_type='case')
            test_case = asset.case
            return {
                **{
                    'id': str(asset.id),
                    'title': asset.title,
                    'module': asset.module,
                    'description': asset.description,
                    'tags': asset.tags,
                    'status': asset.status,
                    'version': asset.version,
                    'is_ai_generated': asset.is_ai_generated,
                    # 'created_by': asset.created_by.username if asset.created_by else None,
                    'created_at': asset.created_at.isoformat(),
                    'updated_at': asset.updated_at.isoformat(),
                },
                **test_case.to_dict(),
            }
        except TestAsset.DoesNotExist:
            return None
    
    
    @staticmethod
    @transaction.atomic
    def create_automation_script(
        title,
        module,
        script_type,
        language,
        framework,
        script_content = '',
        # created_by = None,
        is_ai_generated = False,
        ai_log = {},
        tags = None,
    ):
        # 创建自动化脚本
        asset = AssetManager._create_base_asset(
            asset_type='script',
            title=title,
            module=module,
            # created_by=created_by,
            is_ai_generated=is_ai_generated,
            ai_generation_log=ai_log,
            tags=tags or [],
        )
        
        script = AutomationScript.objects.create(
            asset=asset,
            script_type=script_type,
            language=language,
            framework=framework,
            script_content=script_content,
        )
        
        AssetManager._index_to_vector(asset, f"{title} {script_content[:500]}", {
            'script_type': script_type,
            'language': language,
            'framework': framework,
        })
        
        return script
    
    @staticmethod
    @transaction.atomic
    def update_script(
        script, updated_by = None, **updates):
        # 更新脚本
        asset = script.asset
        
        base_fields = ['title', 'module', 'status', 'tags']
        for field in base_fields:
            if field in updates:
                setattr(asset, field, updates[field])
        asset.updated_by = updated_by
        asset.version += 1
        asset.save()
        
        fields = ['script_type', 'language', 'framework', 'script_content']
        for field in fields:
            if field in updates:
                setattr(script, field, updates[field])
        script.save()
        
        vector_text = f"{asset.title} {script.script_content[:500]}"
        AssetManager._index_to_vector(asset, vector_text, {
            'script_type': script.script_type,
            'language': script.language,
            'framework': script.framework,
        })
        
        return script

    
    @staticmethod
    @transaction.atomic
    def create_data_template(
        title,
        module,
        schema,
        rules,
        data_format = 'json',
        # created_by = None,
        is_ai_generated = False,
    ):
        # 创建数据模板
        asset = AssetManager._create_base_asset(
            asset_type='data_template',
            title=title,
            module=module,
            # created_by=created_by,
            is_ai_generated=is_ai_generated,
        )
        template = TestDataTemplate.objects.create(
            asset=asset,
            schema=schema,
            rules=rules,
            data_format=data_format,
        )
        
        return template
    
    
    @staticmethod
    @transaction.atomic
    def create_bug(
        title,
        module,
        severity,
        reproduction_steps,
        actual,
        expected = '',
        # created_by = None,
        env_info = None,
        is_ai_generated = False,
    ):
        # 创建缺陷
        asset = AssetManager._create_base_asset(
            asset_type='bug',
            title=title,
            module=module,
            # created_by=created_by,
            is_ai_generated=is_ai_generated,
        )
        
        bug = Bug.objects.create(
            asset=asset,
            severity=severity,
            reproduction_steps=reproduction_steps,
            actual=actual,
            expected=expected,
            env_info=env_info or {},
        )
        
        steps = reproduction_steps
        steps = [s.get('action', '') for s in reproduction_steps if isinstance(s, dict)]
        vector_text = f"{title} {actual} {' '.join(steps)}"
        AssetManager._index_to_vector(asset, vector_text, {
            'module': module,
            'severity': severity,
        })
        
        return bug

    @staticmethod
    @transaction.atomic
    def update_bug(
        bug, updated_by = None, **updates):
        # 更新缺陷
        asset = bug.asset
        
        base_fields = ['title', 'module', 'status']
        for field in base_fields:
            if field in updates:
                setattr(asset, field, updates[field])
        asset.updated_by = updated_by
        asset.version += 1
        asset.save()
        
        fields = ['severity', 'bug_status', 'severity', 'reproduction_steps',
                        'actual', 'expected', 'env_info', 'root_cause', 'bug_category']
        for field in fields:
            if field in updates:
                setattr(bug, field, updates[field])
        bug.save()
        
        vector_text = f"{asset.title} {bug.actual} {' '.join(s.get('action', '') for s in bug.reproduction_steps)}"
        AssetManager._index_to_vector(asset, vector_text, {
            'module': asset.module,
            'severity': bug.severity,
        })
        
        return bug
        
    
    @staticmethod
    def create_relation(source_id, target_id, relation_type):
        # 创建资产关联
        try:
            source = TestAsset.objects.get(id=source_id)
            target = TestAsset.objects.get(id=target_id)
        except TestAsset.DoesNotExist:
            return None
        
        relation, _ = AssetRelation.objects.get_or_create(
            source=source,
            target=target,
            relation_type=relation_type,
        )
        return relation
    
    @staticmethod
    def get_related_assets(asset_id, relation_type = None,
        direction = 'both',  # 'outgoing', 'incoming', 'both'
    ):
        # 获取关联资产
        try:
            asset = TestAsset.objects.get(Q(id=asset_id) & ~Q(status='archived'))
        except TestAsset.DoesNotExist:
            return []
        
        results = []
        
        if direction in ('outgoing', 'both'):
            outgoing = AssetRelation.objects.filter(source=asset)
            if relation_type:
                outgoing = outgoing.filter(relation_type=relation_type)
            for rel in outgoing:
                if rel.target.status == 'archived':
                    continue
                results.append({
                    'id': str(rel.id),
                    'direction': 'outgoing',
                    'relation_type': rel.relation_type,
                    'relation_type_display': rel.get_relation_type_display(),
                    'target': {
                        'id': str(rel.target.id),
                        'title': rel.target.title,
                        'asset_type': rel.target.asset_type,
                        'module': rel.target.module,
                    }
                })
        
        if direction in ('incoming', 'both'):
            incoming = AssetRelation.objects.filter(target=asset)
            if relation_type:
                incoming = incoming.filter(relation_type=relation_type)
            for rel in incoming:
                if rel.source.status == 'archived':
                    continue
                results.append({
                'id': str(rel.id),
                'direction': 'incoming',
                'relation_type': rel.relation_type,
                'relation_type_display': rel.get_relation_type_display(),
                'source': {
                    'id': str(rel.source.id),
                    'title': rel.source.title,
                    'asset_type': rel.source.asset_type,
                    'module': rel.source.module,
                }
                })
        
        return results


# 全局单例
asset_manager = AssetManager()