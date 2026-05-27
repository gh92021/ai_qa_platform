import chromadb
from chromadb.utils import embedding_functions
from django.conf import settings
from typing import List, Dict, Optional
import json

class VectorStore:
    # ChromaDB 向量存储服务
    
    def __init__(self):
        self.client = chromadb.PersistentClient(path=str(settings.CHROMA_PERSIST_DIR))
        # self.embedding_fn = embedding_functions.OpenAIEmbeddingFunction(
        #     api_key=settings.DIFY_API_KEY_CASE_GEN.split('-')[0] if False else "",
        #     model_name="text-embedding-ada-002"
        # )
        self.embedding_fn = embedding_functions.DefaultEmbeddingFunction()
        
        # 创建集合
        self.case_collection = self.client.get_or_create_collection(
            name="test_cases",
            embedding_function=self.embedding_fn,
        )
        self.bug_collection = self.client.get_or_create_collection(
            name="bugs",
            embedding_function=self.embedding_fn,
        )
        self.script_collection = self.client.get_or_create_collection(
            name="scripts",
            embedding_function=self.embedding_fn,
        )
    
    def _sanitize_metadata(self, metadata):
        """确保metadata可以被JSON序列化"""
        if metadata is None:
            return {}
        
        sanitized = {}
        for key, value in metadata.items():
            try:
                # 尝试序列化每个值，如果失败则转换为字符串
                json.dumps(value)
                sanitized[key] = value
            except (TypeError, ValueError):
                # 如果无法序列化，转换为字符串
                sanitized[key] = str(value)
        
        return sanitized
    
    def add_asset(self, asset_id, asset_type, content, metadata=None):
        # 根据资产类型添加到对应的集合
        collection_map = {
            'case': self.case_collection,
            'bug': self.bug_collection,
            'script': self.script_collection,
        }
        
        collection = collection_map.get(asset_type)
        if collection:
            # 确保metadata是有效的JSON格式
            clean_metadata = self._sanitize_metadata(metadata or {})
            collection.add(
                documents=[content],
                metadatas=[clean_metadata],
                ids=[asset_id],
            )
        else:
            raise ValueError(f"Unsupported asset type: {asset_type}")
    
    def add_case(self, case_id, content, metadata):
        # 添加测试用例到向量库
        # 确保metadata是有效的JSON格式
        clean_metadata = self._sanitize_metadata(metadata)
        self.case_collection.add(
            documents=[content],
            metadatas=[clean_metadata],
            ids=[case_id],
        )
    
    def delete_asset(self, asset_id, asset_type):
        # 根据资产类型从对应的集合中删除向量记录
        collection_map = {
            'case': self.case_collection,
            'bug': self.bug_collection,
            'script': self.script_collection,
        }
        
        collection = collection_map.get(asset_type)
        if collection:
            try:
                collection.delete(ids=[asset_id])
                return True
            except Exception as e:
                print(f"Failed to delete vector record for asset {asset_id}: {e}")
                return False
        else:
            raise ValueError(f"Unsupported asset type: {asset_type}")
    
    def search_similar(self, query, asset_type=None, n_results=5):
        # 根据资产类型搜索相似项
        collection_map = {
            'case': self.case_collection,
            'bug': self.bug_collection,
            'script': self.script_collection,
        }
        
        if asset_type:
            collection = collection_map.get(asset_type)
            if not collection:
                raise ValueError(f"Unsupported asset type: {asset_type}")
            
            results = collection.query(
                query_texts=[query],
                n_results=n_results,
            )
        else:
            all_results = []
            for asset_type_name, collection in collection_map.items():
                try:
                    result = collection.query(
                        query_texts=[query],
                        n_results=min(n_results, 10),  # 限制每个集合的结果数
                    )
                    
                    for i in range(len(result['ids'][0])):
                        all_results.append({
                            'id': result['ids'][0][i],
                            'content': result['documents'][0][i],
                            'metadata': result['metadatas'][0][i],
                            'distance': result['distances'][0][i],
                            'asset_type': asset_type_name,
                        })
                except Exception as e:
                    continue
            
            # 按距离排序并返回前n_results个结果
            all_results.sort(key=lambda x: x['distance'])
            return all_results[:n_results]
        
        items = []
        for i in range(len(results['ids'][0])):
            items.append({
                'id': results['ids'][0][i],
                'content': results['documents'][0][i],
                'metadata': results['metadatas'][0][i],
                'distance': results['distances'][0][i],
                'asset_type': asset_type,
            })
        return items
    
    def search_similar_cases(self, query, n_results = 5):
        # 搜索相似用例
        results = self.case_collection.query(
            query_texts=[query],
            n_results=n_results,
        )
        
        items = []
        for i in range(len(results['ids'][0])):
            items.append({
                'id': results['ids'][0][i],
                'content': results['documents'][0][i],
                'metadata': results['metadatas'][0][i],
                'distance': results['distances'][0][i],
            })
        return items
    
    def search_similar_bugs(self, query, n_results = 5):
        # 搜索相似缺陷
        results = self.bug_collection.query(
            query_texts=[query],
            n_results=n_results,
        )
        return []
    
    def find_related_assets(self, content):
        # 搜索关联资产
        return {
            'related_cases': self.search_similar_cases(content, n_results=3),
            'related_bugs': self.search_similar_bugs(content, n_results=3),
        }

vector_store = VectorStore()