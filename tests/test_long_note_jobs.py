from creator_workspace.services.fragment_service import FragmentService
from creator_workspace.services.note_segmentation_service import NoteSegmentationService
from creator_workspace.services.source_document_service import SourceDocumentService
from creator_workspace.services.summary_service import SummaryResult, SummaryService
from creator_workspace.workers.workflow_runner import FragmentSummaryRunnable, NoteSegmentationRunnable


class Provider:
    def __init__(self, payload):
        self.payload = payload

    def segment(self, _content):
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


class SelectiveSummaryProvider:
    def summarize(self, transcript):
        if "失败" in transcript:
            raise RuntimeError("single fragment failure")
        return SummaryResult("成功摘要", "fake")


def setup_services(services):
    inbox, jobs, _engine = services
    documents = SourceDocumentService(inbox.session_factory)
    fragments = FragmentService(inbox.session_factory)
    return jobs, documents, fragments


def test_note_segmentation_job_success(services):
    jobs, documents, fragments = setup_services(services)
    document, _ = documents.create(title="长笔记", source_type="apple_notes", raw_content="第一段。\n\n第二段。")
    payload = '{"fragments":[{"start_index":0,"end_index":4},{"start_index":6,"end_index":10}]}'
    job = jobs.create("note_segmentation", "source_document", document.id)
    NoteSegmentationRunnable(
        job.id, document.id, documents, fragments, NoteSegmentationService(Provider(payload)),
        jobs, lambda *_: None, lambda *_: None,
    ).run()
    assert jobs.get(job.id).status == "completed"
    assert len(fragments.list_fragments(document.id)) == 2


def test_note_segmentation_failure_is_saved(services):
    jobs, documents, fragments = setup_services(services)
    document, _ = documents.create(title="失败", source_type="manual", raw_content="内容")
    job = jobs.create("note_segmentation", "source_document", document.id)
    NoteSegmentationRunnable(
        job.id, document.id, documents, fragments, NoteSegmentationService(Provider("invalid")),
        jobs, lambda *_: None, lambda *_: None,
    ).run()
    assert jobs.get(job.id).status == "failed"
    assert documents.get(document.id).status == "failed"


def test_batch_fragment_summary_failure_does_not_affect_other_item(services):
    jobs, documents, fragments = setup_services(services)
    document, _ = documents.create(title="摘要", source_type="manual", raw_content="成功内容\n\n失败内容")
    candidates = NoteSegmentationService().rule_split(document.raw_content)
    created = fragments.replace_candidates(document.id, candidates)
    summary = SummaryService(SelectiveSummaryProvider())
    job_ids = []
    for fragment in created:
        job = jobs.create("fragment_summary", "note_fragment", fragment.id)
        job_ids.append(job.id)
        FragmentSummaryRunnable(
            job.id, fragment.id, fragments, summary, jobs, lambda *_: None, lambda *_: None
        ).run()
    statuses = {jobs.get(job_id).status for job_id in job_ids}
    assert statuses == {"completed", "failed"}
    assert any(item.summary == "成功摘要" for item in fragments.list_fragments(document.id))

