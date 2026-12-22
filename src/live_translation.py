"""Command-line entry for the live translation service."""

from adapters.translation.live_translation import (
    BidirectionalTranslation, DeliveryTracker, LiveTranslation, main, translation_complete,
    translation_repeats, unmatched_english_phrases, unmatched_years, validate_model_direction,
)

__all__ = [
    "BidirectionalTranslation", "DeliveryTracker", "LiveTranslation", "main", "translation_complete",
    "translation_repeats", "unmatched_english_phrases", "unmatched_years", "validate_model_direction",
]

if __name__ == "__main__":
    main()
