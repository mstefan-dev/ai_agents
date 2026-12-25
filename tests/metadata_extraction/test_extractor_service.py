"""Tests for the ExtractorService class."""

from collections.abc import Generator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from src.metadata_extraction.extractor_service import ExtractorService, ExtractorServiceError


class TestExtractorService:
    """Test suite for the ExtractorService class."""

    @pytest.fixture
    def mock_openai_client(self) -> Generator[MagicMock]:
        """Create a mock OpenAI client."""
        mock_client = MagicMock()
        mock_client.get_response.return_value = '{"job_title": "Software Engineer", "company": "Tech Corp"}'
        yield mock_client

    @pytest.fixture
    def mock_notion_service(self) -> Generator[MagicMock]:
        """Create a mock Notion sync service."""
        mock_service = MagicMock()
        yield mock_service

    @pytest.fixture
    def sample_notion_schema(self) -> dict[str, Any]:
        """Create a sample Notion database schema for testing."""
        return {
            "Job Title": {"id": "title", "type": "title"},
            "Company": {"id": "comp", "type": "rich_text"},
            "Status": {
                "id": "stat",
                "type": "status",
                "status": {
                    "options": [
                        {"name": "Applied", "id": "1", "color": "blue"},
                        {"name": "Interview", "id": "2", "color": "yellow"},
                        {"name": "Rejected", "id": "3", "color": "red"},
                    ]
                },
            },
            "Salary": {"id": "sal", "type": "number"},
            "Remote": {"id": "rem", "type": "checkbox"},
            "Skills": {
                "id": "skills",
                "type": "multi_select",
                "multi_select": {
                    "options": [
                        {"name": "Python", "id": "py", "color": "blue"},
                        {"name": "JavaScript", "id": "js", "color": "yellow"},
                        {"name": "React", "id": "react", "color": "green"},
                    ]
                },
            },
            "Application Date": {"id": "date", "type": "date"},
            "Contact Email": {"id": "email", "type": "email"},
            "Company Website": {"id": "url", "type": "url"},
            # Read-only fields that should be ignored
            "Created Time": {"id": "created", "type": "created_time"},
            "Last Edited": {"id": "edited", "type": "last_edited_time"},
        }

    @pytest.fixture
    def sample_job_description(self) -> str:
        """Create a sample job description for testing."""
        return """
        Software Engineer Position at Tech Corp

        We are looking for a talented Software Engineer to join our team.

        Responsibilities:
        - Develop web applications using Python and JavaScript
        - Work with React frontend framework
        - Collaborate with cross-functional teams

        Requirements:
        - Bachelor's degree in Computer Science
        - 3+ years of experience with Python
        - Experience with React and modern web technologies
        - Strong problem-solving skills

        Benefits:
        - Competitive salary: $80,000 - $120,000
        - Remote work options available
        - Health insurance and 401k

        Apply by sending your resume to jobs@techcorp.com
        Visit our website: https://techcorp.com
        """

    def test_init(self, mock_openai_client: MagicMock, mock_notion_service: MagicMock) -> None:
        """Test that the ExtractorService is initialized correctly."""
        # Act
        service = ExtractorService(mock_openai_client, mock_notion_service)

        # Assert
        assert service.openai_service == mock_openai_client
        assert service.notion_service == mock_notion_service

    def test_extract_saved_posting(
        self,
        monkeypatch: pytest.MonkeyPatch,
        mock_openai_client: MagicMock,
        sample_job_description: str,
        sample_notion_schema: dict[str, Any],
    ) -> None:
        service = ExtractorService(mock_openai_client)
        crawl = MagicMock(return_value=sample_job_description)
        monkeypatch.setattr(service, "_crawl_markdown", crawl)
        settings = SimpleNamespace(
            PROMPTS_DIRECTORY=Path(__file__).resolve().parents[2] / "data" / "prompts",
            EXTRACT_METADATA="extract_metadata.txt",
        )
        monkeypatch.setattr("src.metadata_extraction.extractor_service.get_settings", lambda: settings)
        expected = {"Job Title": "Software Engineer", "Company": "Tech Corp", "Remote": True}
        mock_openai_client.get_structured_response.return_value = expected

        result = service.extract_metadata_from_job_url("https://example.com/job", sample_notion_schema, "test-model")

        crawl.assert_called_once_with("https://example.com/job")
        mock_openai_client.get_structured_response.assert_called_once()
        request = mock_openai_client.get_structured_response.call_args.kwargs
        assert sample_job_description in request["sys_prompt"]
        assert request["model_name"] == "test-model"
        assert set(request["schema"]["properties"]) == set(sample_notion_schema) - {"Created Time", "Last Edited"}
        assert result == expected

    def test_failed_crawl_stops_extraction(
        self, monkeypatch: pytest.MonkeyPatch, mock_openai_client: MagicMock
    ) -> None:
        service = ExtractorService(mock_openai_client)
        monkeypatch.setattr(service, "_crawl_markdown", MagicMock(side_effect=RuntimeError("unavailable")))
        with pytest.raises(ExtractorServiceError, match="unavailable"):
            service.extract_metadata_from_job_url("https://example.com/job", {"Title": {"type": "title"}}, "test-model")
        mock_openai_client.get_structured_response.assert_not_called()
