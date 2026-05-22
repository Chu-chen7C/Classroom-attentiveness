"""
Service container for the classroom attention system.

This module provides dependency injection and service lifecycle management
for all application services.
"""

import logging
from typing import Dict, Any, Optional, TYPE_CHECKING
from contextlib import contextmanager

if TYPE_CHECKING:
    from app.services.face_recognition_service import FaceRecognitionService
    from app.services.attention_service import AttentionService
    from app.services.face_embedding_service import FaceEmbeddingService
    from app.services.student_feature_bank import StudentFeatureBank

logger = logging.getLogger(__name__)


class SuggestionService:
    """Service for generating teaching suggestions based on attention stats"""

    def __init__(self):
        from app.services.suggestion_service import generate_suggestions, evaluate_suggestion_effect
        self._generate = generate_suggestions
        self._evaluate = evaluate_suggestion_effect

    def get_suggestions(self, stats: Dict) -> list:
        return self._generate(stats)

    def evaluate(self, before: float, after: float) -> Dict:
        return self._evaluate(before, after)


class ServiceContainer:
    """Dependency injection container for application services"""

    def __init__(self):
        self._services: Dict[str, Any] = {}
        self._initialized = False

    def init_services(self):
        """Initialize all services"""
        if self._initialized:
            return

        try:
            # Initialize core services
            from app.services.face_recognition_service import FaceRecognitionService
            from app.services.attention_service import AttentionService
            from app.services.face_embedding_service import get_face_embedding_service
            from app.services.student_feature_bank import student_feature_bank

            self._services['face_recognition'] = FaceRecognitionService()
            self._services['attention'] = AttentionService()
            self._services['suggestion'] = SuggestionService()
            self._services['face_embedding'] = get_face_embedding_service()
            self._services['student_feature_bank'] = student_feature_bank

            logger.info("All services initialized successfully")
            self._initialized = True

        except Exception as e:
            logger.error(f"Failed to initialize services: {e}")
            raise

    def get_service(self, name: str) -> Any:
        """Get a service by name"""
        if not self._initialized:
            self.init_services()

        service = self._services.get(name)
        if service is None:
            raise KeyError(f"Service '{name}' not found")
        return service

    def shutdown_services(self):
        """Shutdown all services and cleanup resources"""
        logger.info("Shutting down services...")

        for name, service in self._services.items():
            try:
                if hasattr(service, 'shutdown'):
                    service.shutdown()
                logger.info(f"Service '{name}' shut down successfully")
            except Exception as e:
                logger.error(f"Error shutting down service '{name}': {e}")

        self._services.clear()
        self._initialized = False
        logger.info("All services shut down")

    @property
    def face_recognition(self):
        """Get face recognition service"""
        return self.get_service('face_recognition')

    @property
    def attention(self):
        """Get attention service"""
        return self.get_service('attention')

    @property
    def suggestion(self) -> SuggestionService:
        """Get suggestion service"""
        return self.get_service('suggestion')

    def get_service_health(self) -> Dict[str, Any]:
        """Get health status of all services"""
        health = {}

        for name, service in self._services.items():
            try:
                if hasattr(service, 'get_health'):
                    health[name] = service.get_health()
                else:
                    health[name] = {'status': 'unknown'}
            except Exception as e:
                health[name] = {'status': 'error', 'error': str(e)}

        return health


# Global service container instance
_service_container = ServiceContainer()


@contextmanager
def get_service_container():
    """Context manager for service container"""
    container = _service_container
    try:
        container.init_services()
        yield container
    except Exception as e:
        logger.error(f"Error in service container: {e}")
        raise


def get_service(name: str) -> Any:
    """Get a service from the global container"""
    return _service_container.get_service(name)


def shutdown_services():
    """Shutdown all services"""
    _service_container.shutdown_services()


# Convenience functions for specific services
def get_face_recognition_service():
    """Get face recognition service"""
    return get_service('face_recognition')


def get_attention_service():
    """Get attention service"""
    return get_service('attention')


def get_suggestion_service() -> SuggestionService:
    """Get suggestion service"""
    return get_service('suggestion')


def get_face_embedding_service():
    """Get face embedding service"""
    return get_service('face_embedding')


def get_student_feature_bank():
    """Get student feature bank"""
    return get_service('student_feature_bank')