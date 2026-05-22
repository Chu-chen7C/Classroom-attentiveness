"""
模型下载脚本
下载人脸识别所需的模型文件
支持多个镜像源和代理
"""
import os
import urllib.request
import logging
import ssl
import time
from pathlib import Path

logger = logging.getLogger('ModelDownloader')

MODEL_DIR = Path(__file__).parent.parent / 'models'

MODEL_URLS = {
    'face_detection_yunet_2023mar.onnx': {
        'urls': [
            'https://cdn.jsdelivr.net/gh/opencv/opencv_zoo@master/models/face_detection_yunet/face_detection_yunet_2023mar.onnx',
            'https://github.com/opencv/opencv_zoo/raw/master/models/face_detection_yunet/face_detection_yunet_2023mar.onnx',
            'https://ghproxy.com/https://github.com/opencv/opencv_zoo/raw/master/models/face_detection_yunet/face_detection_yunet_2023mar.onnx',
            'https://mirror.ghproxy.com/https://github.com/opencv/opencv_zoo/raw/master/models/face_detection_yunet/face_detection_yunet_2023mar.onnx',
            'https://hub.gitmirror.com/https://github.com/opencv/opencv_zoo/raw/master/models/face_detection_yunet/face_detection_yunet_2023mar.onnx',
        ],
        'size': 5600000,
        'description': 'YuNet人脸检测模型'
    },
    'face_recognition_sface_2021dec.onnx': {
        'urls': [
            'https://cdn.jsdelivr.net/gh/opencv/opencv_zoo@master/models/face_recognition_sface/face_recognition_sface_2021dec.onnx',
            'https://github.com/opencv/opencv_zoo/raw/master/models/face_recognition_sface/face_recognition_sface_2021dec.onnx',
            'https://ghproxy.com/https://github.com/opencv/opencv_zoo/raw/master/models/face_recognition_sface/face_recognition_sface_2021dec.onnx',
            'https://mirror.ghproxy.com/https://github.com/opencv/opencv_zoo/raw/master/models/face_recognition_sface/face_recognition_sface_2021dec.onnx',
            'https://hub.gitmirror.com/https://github.com/opencv/opencv_zoo/raw/master/models/face_recognition_sface/face_recognition_sface_2021dec.onnx',
        ],
        'size': 37000000,
        'description': 'SFace人脸识别模型'
    }
}


def create_ssl_context():
    """创建SSL上下文"""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def download_file_with_retry(urls: list, dest: Path, description: str = '', max_retries: int = 3) -> bool:
    """使用多个URL尝试下载"""
    ssl_context = create_ssl_context()
    
    for url_idx, url in enumerate(urls):
        for attempt in range(max_retries):
            try:
                logger.info("下载 %s (镜像%d, 尝试%d/%d)...", description, url_idx + 1, attempt + 1, max_retries)
                logger.info("URL: %s", url)
                
                opener = urllib.request.build_opener(
                    urllib.request.HTTPSHandler(context=ssl_context)
                )
                urllib.request.install_opener(opener)
                
                start_time = time.time()
                
                def progress_hook(count, block_size, total_size):
                    if total_size > 0:
                        downloaded = count * block_size
                        percent = min(100, int(downloaded * 100 / total_size))
                        elapsed = time.time() - start_time
                        if elapsed > 0 and downloaded > 0:
                            speed = downloaded / elapsed / 1024
                            if count % 5 == 0 or percent == 100:
                                logger.info("进度: %d%%, 速度: %.1f KB/s", percent, speed)
                
                urllib.request.urlretrieve(url, dest, progress_hook)
                
                if dest.exists() and dest.stat().st_size > 1000:
                    logger.info("下载完成: %s (%.1f MB)", dest, dest.stat().st_size / 1024 / 1024)
                    return True
                else:
                    logger.warning("下载的文件太小，可能不完整")
                    if dest.exists():
                        dest.unlink()
                        
            except Exception as e:
                logger.warning("下载失败: %s", e)
                if dest.exists():
                    dest.unlink()
                    
                if attempt < max_retries - 1:
                    wait_time = 2 ** attempt
                    logger.info("等待 %d 秒后重试...", wait_time)
                    time.sleep(wait_time)
        
        logger.warning("镜像 %d 下载失败，尝试下一个镜像...", url_idx + 1)
    
    return False


def check_model_exists(model_name: str) -> bool:
    """检查模型是否存在"""
    model_path = MODEL_DIR / model_name
    if not model_path.exists():
        return False
    
    expected_size = MODEL_URLS.get(model_name, {}).get('size', 0)
    actual_size = model_path.stat().st_size
    
    if expected_size > 0 and actual_size < expected_size * 0.5:
        logger.warning("模型文件可能不完整: %s", model_name)
        return False
    
    return True


def download_all_models(force: bool = False) -> dict:
    """下载所有模型"""
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    
    results = {}
    
    for model_name, info in MODEL_URLS.items():
        model_path = MODEL_DIR / model_name
        
        if not force and check_model_exists(model_name):
            logger.info("模型已存在: %s", model_name)
            results[model_name] = {'status': 'exists', 'path': str(model_path)}
            continue
        
        success = download_file_with_retry(info['urls'], model_path, info['description'])
        results[model_name] = {
            'status': 'downloaded' if success else 'failed',
            'path': str(model_path)
        }
    
    return results


def get_model_status() -> dict:
    """获取模型状态"""
    status = {}
    for model_name in MODEL_URLS:
        status[model_name] = {
            'exists': check_model_exists(model_name),
            'path': str(MODEL_DIR / model_name)
        }
    return status


def print_manual_download_instructions():
    """打印手动下载说明"""
    print("\n" + "=" * 60)
    print("手动下载说明")
    print("=" * 60)
    print("\n如果自动下载失败，请手动下载以下文件：\n")
    
    for model_name, info in MODEL_URLS.items():
        print(f"【{info['description']}】")
        print(f"  文件名: {model_name}")
        print(f"  下载地址:")
        for i, url in enumerate(info['urls']):
            print(f"    {i+1}. {url}")
        print(f"  保存到: {MODEL_DIR / model_name}")
        print()
    
    print("下载完成后，将文件放入以下目录：")
    print(f"  {MODEL_DIR}")
    print()


if __name__ == '__main__':
    logging.basicConfig(
        level=logging.INFO,
        format='%(levelname)s:%(name)s:%(message)s'
    )
    
    print("=" * 60)
    print("人脸识别模型下载工具")
    print("=" * 60)
    
    status = get_model_status()
    print("\n当前模型状态:")
    for name, info in status.items():
        status_text = "[OK] downloaded" if info['exists'] else "[MISSING]"
        print(f"  {name}: {status_text}")
    
    missing = [n for n, i in status.items() if not i['exists']]
    
    if missing:
        print(f"\n需要下载 {len(missing)} 个模型...")
        print("将尝试多个镜像源...\n")
        
        results = download_all_models()
        
        print("\n下载结果:")
        for name, result in results.items():
            print(f"  {name}: {result['status']}")
        
        failed = [n for n, r in results.items() if r['status'] == 'failed']
        if failed:
            print_manual_download_instructions()
        else:
            print("\n✅ 所有模型下载完成！")
    else:
        print("\n✅ 所有模型已就绪！")
