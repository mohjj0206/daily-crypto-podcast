"""Content-neutral production plan shared by Daily and Mini Story renderers.

Editorial source data remains programme-specific. This module normalizes only the
scene and narration metadata consumed by the shared media execution core.
"""
from dataclasses import dataclass, field

from media.timeline import normalize_speaker_key


def _dialogue_text(item):
    if isinstance(item, dict):
        return str(item.get("text") or item.get("spoken_text") or "").strip()
    if isinstance(item, (list, tuple)):
        if len(item) > 1:
            return str(item[1] or "").strip()
        return str(item[0] or "").strip() if item else ""
    return str(item or "").strip()


def _dialogue_role(item):
    if isinstance(item, dict):
        return item.get("role") or item.get("speaker") or "男"
    if isinstance(item, (list, tuple)) and item:
        return item[0]
    return "男"


@dataclass(frozen=True)
class ProductionScene:
    scene_id: str
    title: str
    visual_query: str = ""
    layout: str = ""
    orientation: str = "horizontal"
    metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ProductionNarration:
    role: str
    text: str
    scene_id: str = ""


@dataclass
class ProductionPlan:
    """Validated, renderer-neutral contract for one main or short output."""

    pipeline: str
    title: str
    aspect_ratio: str
    scenes: list
    narration: list
    qa_profile: str = ""
    output_kind: str = "main"
    metadata: dict = field(default_factory=dict)

    def validate_for(self, pipeline):
        expected = str(pipeline or "").strip()
        actual = str(self.pipeline or "").strip()
        if not actual or actual != expected:
            raise ValueError(
                f"Production plan pipeline mismatch: plan={actual!r}, core={expected!r}"
            )
        if self.aspect_ratio not in ("16:9", "9:16"):
            raise ValueError(f"Unsupported production aspect ratio: {self.aspect_ratio!r}")
        scene_ids = [str(scene.scene_id) for scene in self.scenes]
        if len(scene_ids) != len(set(scene_ids)):
            raise ValueError("Production plan contains duplicate scene IDs.")
        for segment in self.narration:
            normalize_speaker_key(segment.role)
            if not segment.text:
                raise ValueError("Production plan contains an empty narration segment.")
        for scene in self.scenes:
            if scene.orientation not in ("horizontal", "vertical"):
                raise ValueError(
                    f"Unsupported scene orientation for {scene.scene_id}: {scene.orientation}"
                )
        return self

    @property
    def scene_count(self):
        return len(self.scenes)

    @property
    def narration_segment_count(self):
        return len(self.narration)

    def summary(self):
        return {
            "pipeline": self.pipeline,
            "title": self.title,
            "aspect_ratio": self.aspect_ratio,
            "output_kind": self.output_kind,
            "qa_profile": self.qa_profile or self.pipeline,
            "scene_count": self.scene_count,
            "narration_segment_count": self.narration_segment_count,
        }

    @classmethod
    def from_daily(cls, sdata, dialogues, *, title="Daily"):
        slides = list((sdata or {}).get("visual_slides") or [])
        scenes = []
        for index, raw in enumerate(slides):
            item = raw if isinstance(raw, dict) else {}
            scenes.append(ProductionScene(
                scene_id=f"daily-{index + 1:03d}",
                title=str(item.get("title") or item.get("slide_title") or item.get("headline") or f"Scene {index + 1}"),
                visual_query=str(item.get("visual_query") or item.get("broll_query") or ""),
                layout=str(item.get("layout") or ""),
                orientation="horizontal",
                metadata={"source_index": index},
            ))
        narration = [
            ProductionNarration(
                role=str(_dialogue_role(item)),
                text=_dialogue_text(item),
            )
            for item in (dialogues or [])
            if _dialogue_text(item)
        ]
        return cls(
            pipeline="daily", title=str(title or "Daily"), aspect_ratio="16:9",
            scenes=scenes, narration=narration, qa_profile="daily",
            output_kind="main", metadata={"source": "daily_market_script"},
        )

    @classmethod
    def from_story(cls, story, pages):
        scenes, narration = [], []
        for index, raw in enumerate(pages or []):
            item = raw if isinstance(raw, dict) else {}
            page = item.get("page") if isinstance(item.get("page"), dict) else item
            scene_id = f"story-{index + 1:03d}"
            scenes.append(ProductionScene(
                scene_id=scene_id,
                title=str(page.get("big") or page.get("title") or f"Scene {index + 1}"),
                visual_query=str(page.get("visual_query") or page.get("broll_query") or ""),
                layout=str(page.get("layout") or page.get("composition") or ""),
                orientation="horizontal",
                metadata={"source_index": index},
            ))
            for dialogue in (page.get("dialogue") or []):
                spoken = _dialogue_text(dialogue)
                if spoken:
                    narration.append(ProductionNarration(
                        role=str(_dialogue_role(dialogue)), text=spoken, scene_id=scene_id,
                    ))
        return cls(
            pipeline="minimal_story",
            title=str((story or {}).get("topic_title") or "Mini Story"),
            aspect_ratio="16:9", scenes=scenes, narration=narration,
            qa_profile="minimal_story", output_kind="main",
            metadata={"source": "prebuilt_story"},
        )

    @classmethod
    def from_special_topic(cls, slides, dialogues, *, title="Special Topic", coin_code=""):
        """Normalize Special Topic's tuple-based slide and dialogue contract."""
        scenes = []
        for index, raw in enumerate(slides or []):
            item = raw if isinstance(raw, (list, tuple)) else (raw,)
            slide_title = item[0] if item else ""
            scenes.append(ProductionScene(
                scene_id=f"special-topic-{index + 1:03d}",
                title=str(slide_title or f"Scene {index + 1}"),
                orientation="horizontal",
                metadata={"source_index": index, "coin": str(coin_code or "")},
            ))
        narration = []
        for index, dialogue in enumerate(dialogues or []):
            spoken = _dialogue_text(dialogue)
            if spoken:
                narration.append(ProductionNarration(
                    role=str(_dialogue_role(dialogue)),
                    text=spoken,
                    scene_id="",
                ))
        return cls(
            pipeline="special_topic",
            title=str(title or "Special Topic"),
            aspect_ratio="16:9",
            scenes=scenes,
            narration=narration,
            qa_profile="special_topic",
            output_kind="main",
            metadata={"source": "coin_special", "coin": str(coin_code or "")},
        )

    @classmethod
    def from_tutorial(cls, tutorial, cards):
        """Normalize Tutorial's generated cards and per-card dialogue groups."""
        scenes, narration = [], []
        for index, raw in enumerate(cards or []):
            card = raw if isinstance(raw, dict) else {}
            scene_id = f"tutorial-{index + 1:03d}"
            scenes.append(ProductionScene(
                scene_id=scene_id,
                title=str(card.get("title") or card.get("headline") or f"Lesson {index + 1}"),
                visual_query=str(card.get("visual_query") or card.get("broll_query") or ""),
                layout=str(card.get("layout") or "tutorial_card"),
                orientation="horizontal",
                metadata={"source_index": index},
            ))
            for line in (card.get("lines") or []):
                spoken = _dialogue_text(line)
                if spoken:
                    narration.append(ProductionNarration(
                        role=str(_dialogue_role(line)),
                        text=spoken,
                        scene_id=scene_id,
                    ))
        return cls(
            pipeline="tutorial",
            title=str((tutorial or {}).get("title") or (tutorial or {}).get("topic_title") or "Tutorial"),
            aspect_ratio="16:9",
            scenes=scenes,
            narration=narration,
            qa_profile="tutorial",
            output_kind="main",
            metadata={"source": "tutorial_cards"},
        )
