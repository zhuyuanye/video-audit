"""初始化 Milvus Collection：risk_frame_embeddings。

用法：
    python scripts/init_milvus.py [--uri http://milvus-standalone:19530]

pymilvus API（已确认，严格按此）：
    from pymilvus import MilvusClient, DataType
    client = MilvusClient(uri=...)
    schema = client.create_schema(auto_id=False)
    schema.add_field(...)  # 逐字段添加
    prepare_index_params + add_index(field_name="embedding", index_type="FLAT", metric_type="COSINE")
    client.create_collection(collection_name=..., schema=..., index_params=...)
    client.load_collection(collection_name=...)

备忘：
    - COSINE 返回 distance 即余弦相似度，越大越相似，直接比较阈值。
    - 写数据用 upsert 保证幂等。
    - Collection 绑定模型版本，不同维度/版本禁止混写，模型升级必须新建 Collection。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 该脚本既支持 ``python scripts/init_milvus.py``，也支持容器内直接执行；
# 直接执行时 Python 仅将 scripts/ 放入 sys.path，因此显式加入项目根目录。
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Milvus 向量维度：ViT-B-32/openai 输出 512 维
EMBEDDING_DIM = 512
def cosine_threshold(score: float, threshold: float = 0.85) -> bool:
    return score >= threshold


def build_schema(client):  # type: ignore[no-untyped-def]
    """构建 Collection schema。"""
    from pymilvus import DataType

    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("id", DataType.INT64, is_primary=True)
    schema.add_field("source_id", DataType.VARCHAR, max_length=128)
    schema.add_field("source_type", DataType.VARCHAR, max_length=64)
    schema.add_field("frame_id", DataType.INT64)
    schema.add_field("timestamp", DataType.FLOAT)
    schema.add_field("label", DataType.VARCHAR, max_length=128)
    schema.add_field("reason", DataType.VARCHAR, max_length=1024)
    schema.add_field("image_path", DataType.VARCHAR, max_length=512)
    schema.add_field("model_version", DataType.VARCHAR, max_length=128)
    schema.add_field("enabled", DataType.BOOL)
    schema.add_field("embedding", DataType.FLOAT_VECTOR, dim=EMBEDDING_DIM)
    schema.add_field("create_time", DataType.INT64)
    return schema


def build_index_params(client):  # type: ignore[no-untyped-def]
    """构建索引参数：embedding 字段 FLAT + COSINE。"""
    index_params = client.prepare_index_params()
    index_params.add_index(
        field_name="embedding",
        index_type="FLAT",
        metric_type="COSINE",
    )
    return index_params


def ensure_loaded(client, collection_name: str) -> None:  # type: ignore[no-untyped-def]
    """Load a collection and reject Loading/NotLoad/NotExist states."""
    client.load_collection(collection_name=collection_name)
    load_state = client.get_load_state(collection_name=collection_name)
    state = str(load_state.get("state", load_state)).lower()
    if state not in {"loaded", "loadstate.loaded", "3"}:
        raise RuntimeError("Milvus Collection is not Loaded")


def init_collection(uri: str, collection_name: str | None = None) -> None:
    """创建、严格校验并加载 Collection。"""
    from pymilvus import MilvusClient

    client = MilvusClient(uri=uri)

    from app.config import get_settings
    settings = get_settings()
    collection_name = collection_name or settings.milvus_collection
    model_version = settings.clip_model_version
    if client.has_collection(collection_name):
        desc = client.describe_collection(collection_name=collection_name)
        fields = desc.get("fields", desc.get("schema", {}).get("fields", []))
        by_name = {f.get("name"): f for f in fields}
        required = {"id", "source_id", "source_type", "frame_id", "timestamp", "label", "reason", "image_path", "model_version", "enabled", "embedding", "create_time"}
        if not required.issubset(by_name) or by_name["embedding"].get("params", {}).get("dim") not in (512, "512"):
            raise RuntimeError("Milvus Collection schema incompatible; must create a new Collection")
        index_names = client.list_indexes(collection_name=collection_name)
        valid_index = False
        for index_name in index_names:
            index = client.describe_index(collection_name=collection_name, index_name=index_name)
            index_text = str(index).upper()
            if "EMBEDDING" in index_text and "FLAT" in index_text and "COSINE" in index_text:
                valid_index = True
                break
        if not valid_index:
            raise RuntimeError("Milvus Collection index incompatible; must create a new Collection")
        ensure_loaded(client, collection_name)
        rows = client.query(collection_name=collection_name, filter=f'model_version != "{model_version}"', output_fields=["model_version"], limit=1)
        if rows:
            raise RuntimeError("Milvus Collection contains another model_version; must create a new Collection")
        print(f"[init_milvus] Collection '{collection_name}' 已存在且契约兼容。")
    else:
        schema = build_schema(client)
        index_params = build_index_params(client)
        client.create_collection(
            collection_name=collection_name,
            schema=schema,
            index_params=index_params,
        )
        print(f"[init_milvus] Collection '{collection_name}' 创建成功。")

    ensure_loaded(client, collection_name)
    print(f"[init_milvus] Collection '{collection_name}' 已加载。")


def main() -> int:
    parser = argparse.ArgumentParser(description="初始化 Milvus Collection")
    parser.add_argument(
        "--uri",
        default=None,
        help="Milvus URI，默认读取 app.config.settings.milvus_uri",
    )
    parser.add_argument(
        "--collection",
        default=None,
        help="Collection 名称",
    )
    args = parser.parse_args()

    uri = args.uri
    if uri is None:
        # 从应用配置读取默认值
        from app.config import get_settings

        uri = get_settings().milvus_uri

    print(f"[init_milvus] 使用 Milvus URI: {uri}")
    init_collection(uri, args.collection)
    return 0


if __name__ == "__main__":
    sys.exit(main())
