#!/usr/bin/env python3
"""
Script Quality Gates
Validates generated scripts meet quality standards before video creation
"""

import re
from typing import List, Tuple, Dict
from dataclasses import dataclass


@dataclass
class ValidationResult:
    is_valid: bool
    score: float
    issues: List[str]
    strengths: List[str]

    def __str__(self):
        status = "✅ VALID" if self.is_valid else "❌ NEEDS IMPROVEMENT"
        result = f"{status} (Score: {self.score:.0f}/100)\n"

        if self.strengths:
            result += "\n  Strengths:\n"
            for s in self.strengths:
                result += f"    ✓ {s}\n"

        if self.issues:
            result += "\n  Issues:\n"
            for i in self.issues:
                result += f"    ⚠️  {i}\n"

        return result


class ScriptValidator:
    """Validates scripts for quality standards"""

    def __init__(self):
        self.emotional_triggers = [
            "felt",
            "heart",
            "tears",
            "gasp",
            "shock",
            "emotion",
            "sad",
            "cry",
            "deceased",
            "lost",
            "imaginary",
            "childhood",
            "memory",
            "remember",
            "discover",
            "realize",
            "find out",
            "revealed",
            "truth",
            "secret",
        ]

        self.twist_indicators = [
            "then",
            "suddenly",
            "realized",
            "discover",
            "found out",
            "turns out",
            "but",
            "however",
            "actually",
            "revealed",
            "secret",
            "truth",
            "impossible",
            "wrong",
            "mistake",
            "accident",
        ]

        self.question_patterns = [
            r"what if",
            r"how would",
            r"would you",
            r"have you ever",
            r"imagine",
            r"picture this",
        ]

    def validate(
        self, script: str, hook: str, theme: str = "mystery_creepy"
    ) -> ValidationResult:
        """Full validation of a script"""
        issues = []
        strengths = []
        score = 50.0

        word_count = len(script.split())

        # 1. Check hook is in first 5 seconds (first 50 words)
        hook_check = self._check_hook_placement(script, hook)
        if hook_check[0]:
            score += 15
            strengths.append("Hook present in first 5 seconds")
        else:
            score -= 15
            issues.append(f"Hook not in first 5 seconds: {hook_check[1]}")

        # 2. Check script length (45-55 seconds optimal)
        length_check = self._check_length(word_count)
        if length_check[0]:
            score += 10
            strengths.append(f"Optimal length: {word_count} words (~45-55 seconds)")
        else:
            score -= 10
            issues.append(length_check[1])

        # 3. Check for emotional triggers
        emotion_check = self._check_emotional_triggers(script)
        if emotion_check[0]:
            score += 15
            strengths.append(f"Strong emotional triggers ({emotion_check[1]} found)")
        else:
            score -= 10
            issues.append("Weak emotional content - needs more emotional hooks")

        # 4. Check for twist/climax
        twist_check = self._check_twist_ending(script)
        if twist_check[0]:
            score += 15
            strengths.append("Clear twist/revelation in ending")
        else:
            score -= 10
            issues.append("No clear twist or climax detected")

        # 5. Check hook quality (question-based)
        hook_quality = self._check_hook_quality(hook)
        if hook_quality[0]:
            score += 10
            strengths.append("Question-based hook (proven retention driver)")
        else:
            score -= 5
            issues.append("Hook should be question-based for better retention")

        # 6. Check pacing (sentence variety)
        pacing_check = self._check_pacing(script)
        if pacing_check[0]:
            score += 10
            strengths.append("Good sentence variety for pacing")
        else:
            score -= 5
            issues.append("Pacing could be improved with shorter sentences")

        # Theme-specific checks
        if theme == "mystery_creepy":
            horror_check = self._check_horror_elements(script)
            if horror_check[0]:
                score += 5
                strengths.append("Effective emotional horror elements")
            else:
                issues.append("Consider adding more impossible/supernatural elements")

        # Clamp score to 0-100
        score = max(0.0, min(100.0, score))

        # Valid if score >= 70
        is_valid = score >= 70 and word_count <= 120

        if word_count > 120:
            issues.append(
                f"Script is far too long: {word_count} words. Likely prompt leakage or model reasoning instead of a final Short."
            )

        return ValidationResult(
            is_valid=is_valid, score=score, issues=issues, strengths=strengths
        )

    def _check_hook_placement(self, script: str, hook: str) -> Tuple[bool, str]:
        """Check if hook is in first 50 words"""
        first_50_words = " ".join(script.split()[:50]).lower()
        hook_key_phrases = hook.lower().split()[2:5]  # Key words from hook

        if any(phrase in first_50_words for phrase in hook_key_phrases):
            return True, "Hook found in opening"

        # Check if hook is anywhere in first 100 chars
        if hook[:30].lower() in script[:100].lower():
            return True, "Hook variant found in opening"

        return False, "Hook may be buried in script"

    def _check_length(self, word_count: int) -> Tuple[bool, str]:
        """Check if script is optimal length"""
        if 70 <= word_count <= 85:
            return True, f"Optimal length: {word_count} words"
        elif word_count < 60:
            return (
                False,
                f"Too short: {word_count} words (target 70-85 for 45-55 seconds)",
            )
        elif word_count > 90:
            return (
                False,
                f"Too long: {word_count} words (target 70-85 for 45-55 seconds)",
            )
        else:
            return True, f"Acceptable length: {word_count} words"

    def _check_emotional_triggers(self, script: str) -> Tuple[bool, int]:
        """Check for emotional trigger words"""
        script_lower = script.lower()
        found_triggers = [t for t in self.emotional_triggers if t in script_lower]

        if len(found_triggers) >= 3:
            return True, len(found_triggers)
        elif len(found_triggers) >= 1:
            return True, len(found_triggers)
        else:
            return False, 0

    def _check_twist_ending(self, script: str) -> Tuple[bool, str]:
        """Check for twist/revelation in last third of script"""
        words = script.split()
        third_point = len(words) // 3
        ending = " ".join(words[-third_point:]).lower()

        found_indicators = [t for t in self.twist_indicators if t in ending]

        if len(found_indicators) >= 2:
            return True, "Strong twist indicators"
        elif len(found_indicators) >= 1:
            return True, "Some twist indicators"
        else:
            return False, "No clear twist detected"

    def _check_hook_quality(self, hook: str) -> Tuple[bool, str]:
        """Check if hook is question-based"""
        hook_lower = hook.lower()

        # Check for question mark
        if "?" in hook:
            return True, "Question-based hook"

        # Check for question patterns
        for pattern in self.question_patterns:
            if re.search(pattern, hook_lower):
                return True, "Question-pattern hook"

        # Check for second person (engaging)
        if any(word in hook_lower for word in ["you", "your", "you're"]):
            return True, "Second-person hook"

        return False, "Statement-based hook"

    def _check_pacing(self, script: str) -> Tuple[bool, str]:
        """Check sentence variety for pacing"""
        sentences = re.split(r"[.!?]+", script)
        sentences = [s.strip() for s in sentences if s.strip()]

        if len(sentences) < 5:
            return False, "Too few sentences"

        # Calculate sentence lengths
        lengths = [len(s.split()) for s in sentences]
        avg_length = sum(lengths) / len(lengths)

        # Good pacing has variety (some short, some medium)
        short_sentences = sum(1 for l in lengths if l <= 5)
        medium_sentences = sum(1 for l in lengths if 6 <= l <= 12)

        if short_sentences >= 2 and medium_sentences >= 3:
            return (
                True,
                f"Good variety: {short_sentences} short, {medium_sentences} medium sentences",
            )
        else:
            return False, "Limited sentence variety"

    def _check_horror_elements(self, script: str) -> Tuple[bool, int]:
        """Check for emotional horror elements"""
        horror_indicators = [
            "impossible",
            "wrong",
            "mistake",
            "dead",
            "deceased",
            "ghost",
            "imaginary",
            "real",
            "actually",
            "truth",
            "secret",
            "hidden",
            "discover",
            "find",
            "realized",
            "remember",
            "forgotten",
        ]

        script_lower = script.lower()
        found = [h for h in horror_indicators if h in script_lower]

        return len(found) >= 3, len(found)

    def quick_check(self, script: str) -> Dict:
        """Quick validation for rapid iteration"""
        word_count = len(script.split())

        return {
            "word_count": word_count,
            "has_question_hook": "?" in script[:100],
            "emotional_density": sum(
                1 for t in self.emotional_triggers if t in script.lower()
            ),
            "twist_indicators": sum(
                1 for t in self.twist_indicators if t in script.lower()[-100:]
            ),
            "estimated_duration": word_count * 0.65,  # ~0.65 seconds per word
        }

    def suggest_improvements(self, script: str, hook: str) -> List[str]:
        """Suggest specific improvements"""
        suggestions = []

        result = self.validate(script, hook)

        if not result.is_valid:
            suggestions.append(f"Current score: {result.score:.0f}/100 (needs 70+)")

            for issue in result.issues:
                if "hook not in first" in issue.lower():
                    suggestions.append("→ Move hook to very first line of script")
                elif "too short" in issue.lower():
                    suggestions.append(
                        "→ Add more detail to story (aim for 70-85 words)"
                    )
                elif "too long" in issue.lower():
                    suggestions.append(
                        "→ Trim unnecessary details (aim for 70-85 words)"
                    )
                elif "emotional" in issue.lower():
                    suggestions.append(
                        "→ Add emotional words: felt, heart, realized, discovered"
                    )
                elif "twist" in issue.lower():
                    suggestions.append(
                        "→ End with a revelation or impossible discovery"
                    )
                elif "question" in issue.lower():
                    suggestions.append(
                        "→ Change hook to a question (What if...? Would you...?)"
                    )
        else:
            suggestions.append(
                f"✅ Script passes validation (Score: {result.score:.0f}/100)"
            )
            suggestions.append("→ This script is ready for video generation!")

        return suggestions


def validate_script(
    script: str, hook: str, theme: str = "emotional_horror"
) -> ValidationResult:
    """Convenience function for quick validation"""
    validator = ScriptValidator()
    return validator.validate(script, hook, theme)


if __name__ == "__main__":
    print("🧪 Testing Script Quality Gates...")

    # Test with a good script
    good_script = """What if your childhood drawings predicted your exact future?

Sarah found her old sketchbook in the attic. Every drawing showed events that happened last week. The house she drew at age seven was the one she bought yesterday. The face she sketched at nine was the stranger who helped her yesterday. She felt her heart race as she turned the page. The clock she drew showed 3:47 PM. She checked her phone. It was 3:47 PM. Then she realized the drawing showed her reading this page at 3:47 PM."""

    validator = ScriptValidator()

    print("\n" + "=" * 70)
    print("TEST 1: Good Script")
    print("=" * 70)
    result1 = validator.validate(good_script, good_script.split("\n")[0])
    print(result1)

    # Test with a weak script
    weak_script = """This is a story about a person. They did some things and then something happened. It was interesting. The end."""

    print("\n" + "=" * 70)
    print("TEST 2: Weak Script")
    print("=" * 70)
    result2 = validator.validate(weak_script, "This is a story")
    print(result2)

    print("\n💡 SUGGESTIONS FOR WEAK SCRIPT:")
    for suggestion in validator.suggest_improvements(weak_script, "This is a story"):
        print(f"  {suggestion}")

    print("\n✅ Script Quality Gates operational!")
