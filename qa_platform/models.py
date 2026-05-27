from django.db import models
from django.contrib.auth.models import User
import uuid


class TestAsset(models.Model):
    # 测试资产基表，存放通用字段和关联关系
    
    ASSET_TYPES = [
        ('case', '测试用例'),
        ('script', '自动化脚本'),
        ('data_template', '测试数据模板'),
        ('bug', '缺陷'),
        ('requirement', '需求'),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    asset_type = models.CharField(max_length=20, choices=ASSET_TYPES)
    
    # 通用业务字段
    title = models.CharField(max_length=500)
    module = models.CharField(max_length=100, db_index=True)
    description = models.TextField(blank=True, default='')
    tags = models.JSONField(default=list, blank=True)
    
    version = models.IntegerField(default=1)
    status = models.CharField(
        max_length=20,
        choices=[
            ('draft', '草稿'),
            ('active', '生效中'),
            ('deprecated', '已废弃'),
            ('archived', '已归档'),
        ],
        default='draft',
    )
    
    # created_by = models.ForeignKey(
    #     User, on_delete=models.SET_NULL, null=True, blank=True,
    #     related_name='created_assets'
    # )
    # updated_by = models.ForeignKey(
    #     User, on_delete=models.SET_NULL, null=True, blank=True,
    #     related_name='updated_assets'
    # )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    # AI 相关
    is_ai_generated = models.BooleanField(default=False)
    ai_generation_log = models.JSONField(default=dict, blank=True)
    embedding_id = models.CharField(max_length=100, blank=True, default='')
    
    class Meta:
        db_table = 'test_asset'
        ordering = ['-updated_at']
        indexes = [
            models.Index(fields=['asset_type', 'module']),
            models.Index(fields=['asset_type', 'status']),
            models.Index(fields=['module', 'status']),
        ]
    
    def __str__(self):
        return f"[{self.get_asset_type_display()}] {self.title}"
    
    def get_specific_instance(self):
        type_map = {
            'case': TestCase,
            'script': AutomationScript,
            'data_template': TestDataTemplate,
            'bug': Bug,
            'requirement': Requirement,
        }
        model_class = type_map.get(self.asset_type)
        if model_class:
            try:
                return getattr(self, self.asset_type)
            except model_class.DoesNotExist:
                return None
        return None

class AssetRelation(models.Model):
    # 资产关联关系
    
    RELATION_TYPES = [
        ('covers', '需求覆盖'),
        ('tested_by', '被测试'),
        ('generated_from', '生成自'),
        ('uses', '使用'),
        ('related_to', '相关'),
        ('blocks', '阻塞'),
        ('duplicates', '重复'),
        ('parent_of', '父级'),
        ('child_of', '子级'),
        ('references', '引用'),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source = models.ForeignKey(
        TestAsset, on_delete=models.CASCADE, related_name='source_relations'
    )
    target = models.ForeignKey(
        TestAsset, on_delete=models.CASCADE, related_name='target_relations'
    )
    relation_type = models.CharField(max_length=20, choices=RELATION_TYPES)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'asset_relation'
        unique_together = ['source', 'target', 'relation_type']
    
    def __str__(self):
        return f"{self.source.title} -[{self.get_relation_type_display()}]-> {self.target.title}"


class TestCase(models.Model):
    # 测试用例
    
    PRIORITY_CHOICES = [
        ('P0', 'P0'),
        ('P1', 'P1'),
        ('P2', 'P2'),
        ('P3', 'P3'),
    ]
    
    CASE_TYPES = [
        ('functional', '功能测试'),
        ('api', '接口测试'),
        ('ui', 'UI测试'),
        ('performance', '性能测试'),
        ('integration', '集成测试'),
        ('regression', '回归测试'),
        ('smoke', '冒烟测试'),
    ]
    
    asset = models.OneToOneField(
        TestAsset, on_delete=models.CASCADE, primary_key=True, related_name='case'
    )
    
    precondition = models.TextField(blank=True, default='')
    steps = models.JSONField(default=list)  # [{"step": 1, "action": "...", "data": "..."}]
    expected = models.TextField(blank=True, default='')
    actual = models.TextField(blank=True, default='')
    priority = models.CharField(max_length=2, choices=PRIORITY_CHOICES, default='P2')
    case_type = models.CharField(max_length=20, choices=CASE_TYPES, default='functional')
    is_automated = models.BooleanField(default=False)
    
    review_status = models.CharField(
        max_length=20,
        choices=[
            ('pending', '待评审'),
            ('approved', '已通过'),
            ('rejected', '已驳回'),
            ('needs_revision', '需修改'),
        ],
        default='pending',
    )
    review_comments = models.JSONField(default=list, blank=True)
    ai_review_score = models.FloatField(null=True, blank=True)
    
    class Meta:
        db_table = 'test_case'
    
    def __str__(self):
        return f"TestCase: {self.asset.title}"
    
    def to_dict(self):
        return {
            'id': str(self.asset.id),
            'title': self.asset.title,
            'module': self.asset.module,
            'precondition': self.precondition,
            'steps': self.steps,
            'expected': self.expected,
            'priority': self.priority,
            'case_type': self.case_type,
            'tags': self.asset.tags,
            'status': self.asset.status,
            'is_automated': self.is_automated,
            'review_status': self.review_status,
            'is_ai_generated': self.asset.is_ai_generated,
        }


class AutomationScript(models.Model):
    # 自动化脚本
    
    SCRIPT_TYPES = [
        ('api', '接口自动化'),
        ('ui', 'UI自动化'),
        ('mobile', '移动端自动化'),
        ('performance', '性能脚本'),
    ]
    
    LANGUAGES = [
        ('python', 'Python'),
        ('java', 'Java'),
        ('javascript', 'JavaScript'),
        ('go', 'Go'),
    ]
    
    FRAMEWORKS = [
        ('pytest', 'Pytest'),
        ('unittest', 'Unittest'),
        ('testng', 'TestNG'),
        ('junit', 'JUnit'),
        ('selenium', 'Selenium'),
        ('playwright', 'Playwright'),
        ('appium', 'Appium'),
        ('locust', 'Locust'),
    ]
    
    asset = models.OneToOneField(
        TestAsset, on_delete=models.CASCADE, primary_key=True, related_name='script'
    )
    
    script_type = models.CharField(max_length=20, choices=SCRIPT_TYPES, default='api')
    language = models.CharField(max_length=20, choices=LANGUAGES, default='python')
    framework = models.CharField(max_length=30, choices=FRAMEWORKS, default='pytest')
    script_content = models.TextField(blank=True, default='')
    script_path = models.CharField(max_length=500, blank=True, default='')
    # dependencies = models.JSONField(default=list, blank=True)
    # env_variables = models.JSONField(default=dict, blank=True)
    
    last_run_status = models.CharField(
        max_length=20,
        choices=[
            ('never', '从未执行'),
            ('passed', '通过'),
            ('failed', '失败'),
            ('error', '错误'),
            ('skipped', '跳过'),
        ],
        default='never',
    )
    last_run_time = models.DateTimeField(null=True, blank=True)
    run_count = models.IntegerField(default=0)
    success_rate = models.FloatField(default=0.0)
    
    self_healing_enabled = models.BooleanField(default=True)
    last_healing_time = models.DateTimeField(null=True, blank=True)
    healing_history = models.JSONField(default=list, blank=True)
    
    class Meta:
        db_table = 'automation_script'
    
    def __str__(self):
        return f"Script: {self.asset.title}"
    
    def to_dict(self):
        return {
            'id': str(self.asset.id),
            'title': self.asset.title,
            'script_type': self.script_type,
            'language': self.language,
            'framework': self.framework,
            'script_content': self.script_content,
            'last_run_status': self.last_run_status,
            'success_rate': self.success_rate,
            'tags': self.asset.tags,
        }


class TestDataTemplate(models.Model):
    # 测试数据模板
    
    DATA_FORMATS = [
        ('json', 'JSON'),
        ('csv', 'CSV'),
        ('sql', 'SQL'),
        ('yaml', 'YAML'),
        ('custom', '自定义'),
    ]
    
    asset = models.OneToOneField(
        TestAsset, on_delete=models.CASCADE, primary_key=True, related_name='data_template'
    )
    
    data_format = models.CharField(max_length=20, choices=DATA_FORMATS, default='json')
    schema = models.JSONField(default=dict)
    rules = models.JSONField(default=dict)
    constraints = models.JSONField(default=dict, blank=True)
    field_desc = models.JSONField(default=dict, blank=True)
    
    gen_count = models.IntegerField(default=1, help_text='每次生成的记录数')
    is_reusable = models.BooleanField(default=True)
    
    class Meta:
        db_table = 'test_data_template'
    
    def __str__(self):
        return f"DataTemplate: {self.asset.title}"
    
    def to_dict(self):
        return {
            'id': str(self.asset.id),
            'title': self.asset.title,
            'data_format': self.data_format,
            'schema': self.schema,
            'rules': self.rules,
            'gen_count': self.gen_count,
        }


class Bug(models.Model):
    # 缺陷
    
    SEVERITY_CHOICES = [
        ('blocker', '阻塞'),
        ('critical', '严重'),
        ('major', '一般'),
        ('minor', '轻微'),
        ('trivial', '建议'),
    ]
    
    BUG_STATUS = [
        ('new', '新建'),
        ('confirmed', '已确认'),
        ('assigned', '已分配'),
        ('in_progress', '修复中'),
        ('fixed', '已修复'),
        ('verified', '已验证'),
        ('closed', '已关闭'),
        ('reopened', '重新打开'),
        ('rejected', '已拒绝'),
    ]
    
    asset = models.OneToOneField(
        TestAsset, on_delete=models.CASCADE, primary_key=True, related_name='bug'
    )
    
    severity = models.CharField(max_length=20, choices=SEVERITY_CHOICES, default='major')
    bug_status = models.CharField(max_length=20, choices=BUG_STATUS, default='new')
    reproduction_steps = models.JSONField(default=list)
    env_info = models.JSONField(default=dict)
    actual = models.TextField(blank=True, default='')
    expected = models.TextField(blank=True, default='')
    
    bug_category = models.CharField(max_length=50, blank=True, default='')
    root_cause = models.TextField(blank=True, default='')
    # assigned_to = models.ForeignKey(
    #     User, on_delete=models.SET_NULL, null=True, blank=True,
    #     related_name='assigned_bugs'
    # )
    
    ai_analysis = models.JSONField(default=dict, blank=True)
    related_knowledge_ids = models.JSONField(default=list, blank=True)
    
    class Meta:
        db_table = 'bug'
    
    def __str__(self):
        return f"Bug: {self.asset.title}"
    
    def to_dict(self):
        return {
            'id': str(self.asset.id),
            'title': self.asset.title,
            'severity': self.severity,
            'bug_status': self.bug_status,
            'reproduction_steps': self.reproduction_steps,
            'actual': self.actual,
            'expected': self.expected,
            'env_info': self.env_info,
        }


class Requirement(models.Model):
    # 需求
    
    asset = models.OneToOneField(
        TestAsset, on_delete=models.CASCADE, primary_key=True, related_name='requirement'
    )
    
    source = models.CharField(max_length=100, blank=True, default='')
    source_url = models.URLField(blank=True, default='')
    priority = models.CharField(max_length=10, default='medium')
    req_content = models.TextField(blank=True, default='')
    criteria = models.JSONField(default=list)
    buz_rules = models.JSONField(default=list)
    
    # AI分析
    test_points = models.JSONField(default=list, blank=True)
    
    class Meta:
        db_table = 'requirement'
    
    def __str__(self):
        return f"Requirement: {self.asset.title}"
    
    def to_dict(self):
        return {
            'id': str(self.asset.id),
            'title': self.asset.title,
            'source': self.source,
            'criteria': self.criteria,
            'buz_rules': self.buz_rules,
        }


class AIGenerationLog(models.Model):
    # AI 操作日志
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request_type = models.CharField(max_length=50)
    input_data = models.JSONField(default=dict)
    output_data = models.JSONField(default=dict)
    
    dify_conversation_id = models.CharField(max_length=100, blank=True, default='')
    dify_workflow_id = models.CharField(max_length=100, blank=True, default='')
    
    tokens_used = models.IntegerField(default=0)
    latency_ms = models.IntegerField(default=0)
    
    status = models.CharField(
        max_length=20,
        choices=[('success', '成功'), ('failed', '失败'), ('partial', '部分成功')],
        default='success',
    )
    error_message = models.TextField(blank=True, default='')
    
    related_assets = models.ManyToManyField(TestAsset, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'ai_generation_log'
        ordering = ['-created_at']


class TestExecution(models.Model):
    # 测试执行记录
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    test_case = models.ForeignKey(TestCase, on_delete=models.CASCADE, related_name='executions', null=True, blank=True)
    script = models.ForeignKey(AutomationScript, on_delete=models.SET_NULL, null=True, blank=True, related_name='executions')
    status = models.CharField(
        max_length=20,
        choices=[
            ('passed', '通过'),
            ('failed', '失败'),
            ('error', '错误'),
            ('skipped', '跳过'),
        ],
    )
    
    run_time = models.DateTimeField(auto_now_add=True)
    duration_ms = models.IntegerField(default=0)
    error_log = models.TextField(blank=True, default='')
    error_screenshot = models.URLField(blank=True, default='')
    ai_analysis = models.JSONField(default=dict, blank=True)
    
    env = models.CharField(max_length=50, blank=True, default='')
    executor = models.CharField(max_length=100, blank=True, default='')
    
    class Meta:
        db_table = 'test_execution'
        ordering = ['-run_time']

    def __str__(self):
        script_title = self.script.asset.title if self.script else "N/A"
        return f"TestExecution: {script_title} - {self.status} ({self.run_time})"