"""Offline study curriculum ported faithfully from education/Tutor.swift."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .core import words
from .personality import PersonalityEngine


@dataclass(frozen=True)
class LessonStep:
    title: str
    english: str
    telugu_english: str
    code: str
    question_english: str
    question_telugu_english: str
    quiz_hint: str


class Tutor:
    MODES = PersonalityEngine.MODES
    LANGUAGES = PersonalityEngine.LANGUAGES
    SUPPORTED_TOPICS = ["java", "java loops", "python", "swift", "arrays", "git"]

    _JAVA_LESSONS = [
        LessonStep(
            title="Java Basics & Program Structure",
            english="In Java, every program lives inside a class, and execution begins inside the main method. Variables have explicit types like int, double, and String.",
            telugu_english="Java lo prathi program oka class lopala untundi. Program run ayinappudu main method nunchi start avuthundi. int, String lanti data types mundhe cheppali.",
            code=(
                "public class HelloMitra {\n"
                "    public static void main(String[] args) {\n"
                '        String name = "Mitra";\n'
                "        int level = 2;\n"
                '        System.out.println("Hello " + name + " v" + level);\n'
                "    }\n"
                "}"
            ),
            question_english="What will System.out.println print if level changes to 3?",
            question_telugu_english="level ni 3 ki marchithe screen meeda em print avuthundi?",
            quiz_hint="It prints: Hello Mitra v3",
        ),
        LessonStep(
            title="Java Loops (for & while)",
            english="A loop repeats a block of code while a condition stays true. Use a for loop when you know the count, and a while loop when waiting for a condition.",
            telugu_english="Loop ante oka pani malli malli cheyadam. Condition nijam ayinantha varaku code repeat avuthundi. Enni saarlu telisthe for loop, lekapothe while loop vadatham.",
            code=(
                "for (int i = 1; i <= 3; i++) {\n"
                '    System.out.println("Step " + i);\n'
                "}"
            ),
            question_english="What numbers does this loop print, and when does it stop?",
            question_telugu_english="Ee loop 1 nunchi 3 varaku em print chesthundi? i = 4 ayinappudu enduku aagipothundi?",
            quiz_hint="It prints Step 1, Step 2, Step 3 and stops when i becomes 4 because 4 <= 3 is false.",
        ),
        LessonStep(
            title="Java Arrays & Methods",
            english="An array stores fixed-size values of the same type accessed by 0-based index. Methods organize reusable logic with inputs and a return type.",
            telugu_english="Array lo same type values ni index (0 nunchi start) tho save cheyachu. Method ante oka pani chese reusable code block.",
            code=(
                "int[] scores = {85, 92, 78};\n"
                'System.out.println("First: " + scores[0]);'
            ),
            question_english="What index gets the value 78 in scores?",
            question_telugu_english="scores array lo 78 ravali ante index entha ivvali?",
            quiz_hint="Index 2 (scores[2]), because array indices start at 0.",
        ),
    ]

    _PYTHON_LESSONS = [
        LessonStep(
            title="Python Basics & Variables",
            english="Python uses clean indentation instead of braces, and variables automatically infer their type from the value assigned.",
            telugu_english="Python lo curly braces badulu indentation vadatham. Variable ki mundhe type rayalsina avasaram ledu — value batti automatic ga theeskuntundi.",
            code=(
                'language = "Python"\n'
                "lessons = 3\n"
                'print(f"Learning {language} - step {lessons}")'
            ),
            question_english="What happens if you change lessons to lessons + 1 before print?",
            question_telugu_english="print mundu lessons = lessons + 1 rasthe output em vasthundi?",
            quiz_hint="It prints: Learning Python - step 4",
        ),
        LessonStep(
            title="Python Loops & Functions",
            english="Use def to define a function and for item in sequence to iterate cleanly over lists or ranges.",
            telugu_english="Function rayadaniki def vadatham. List leda range lo prathi item meeda loop cheyadaniki for vadatham.",
            code=(
                "def greet(names):\n"
                "    for name in names:\n"
                '        print("Hi", name)\n\n'
                'greet(["Mitra", "Riya"])'
            ),
            question_english='How many lines will greet(["Mitra", "Riya"]) print?',
            question_telugu_english="Ee code run chesthe enni lines print avuthayi?",
            quiz_hint="Two lines: Hi Mitra, then Hi Riya.",
        ),
    ]

    _SWIFT_LESSONS = [
        LessonStep(
            title="Swift Basics (let, var & Optionals)",
            english="In Swift, prefer let for constants and var for variables. Optionals (?) safely represent values that might be nil.",
            telugu_english="Swift lo marchakoodani values ki let, marchagalam ane values ki var vadatham. Value nil undochu ante Optional (?) vadatham.",
            code=(
                'let assistant = "Mitra"\n'
                "var tasksCompleted = 1\n"
                "tasksCompleted += 1\n"
                'print("\\(assistant): \\(tasksCompleted) tasks")'
            ),
            question_english="Why would changing var tasksCompleted to let tasksCompleted fail to compile?",
            question_telugu_english="var badulu let pedithe tasksCompleted += 1 line enduku error isthundi?",
            quiz_hint="Because let creates a constant that cannot be mutated after initialization.",
        ),
    ]

    _GIT_LESSONS = [
        LessonStep(
            title="Git Core Workflow",
            english="Git tracks snapshots of your project. Check modified files with git status, stage with git add, and record a snapshot with git commit.",
            telugu_english="Git mana project changes ni snapshots laaga save chesthundi. git status tho changes chusi, git add tho stage chesi, git commit tho save chestham.",
            code=(
                "git status\n"
                "git add README.md\n"
                'git commit -m "Update project notes"'
            ),
            question_english="Which command shows untracked and modified files without changing anything?",
            question_telugu_english="Files em change cheyakunda status chupinche command edhi?",
            quiz_hint="git status",
        ),
    ]

    @classmethod
    def resolve_curriculum(cls, topic: str) -> tuple[str, list[LessonStep]] | None:
        q = words(topic)
        if "java" in q:
            return ("java", cls._JAVA_LESSONS)
        if "python" in q:
            return ("python", cls._PYTHON_LESSONS)
        if "swift" in q:
            return ("swift", cls._SWIFT_LESSONS)
        if "array" in q:
            return ("java", [cls._JAVA_LESSONS[2]])
        if "git" in q:
            return ("git", cls._GIT_LESSONS)
        return None

    @classmethod
    def deliver(
        cls,
        topic: str,
        action: str,
        current_step: int,
        mode: str,
        language: str,
        personality: PersonalityEngine,
    ) -> dict[str, Any]:
        resolved = cls.resolve_curriculum(topic)
        if not resolved:
            if language == "Telugu + English":
                msg = (
                    "Built-in study guide lo ippatiki Java, Python, Swift, Arrays, mariyu Git lessons unnayi. "
                    f"'{topic}' local curriculum lo ledu — Java leda Python nunchi start cheddama?"
                )
            else:
                msg = (
                    "Mitra's built-in offline study curriculum currently covers Java, Python, Swift, Arrays, and Git "
                    f"(without an external LLM). '{topic}' is not in the local curriculum yet — want to try Java or Python?"
                )
            return {"reply": msg, "resolvedTopic": topic, "nextStep": 0, "supported": False}

        key, lessons = resolved
        index = current_step
        if key == "java" and "loop" in words(topic) and action == "explain":
            index = 1
        elif action == "next":
            index = (current_step + 1) % len(lessons)
        elif index >= len(lessons) or index < 0:
            index = 0

        lesson = lessons[index]
        is_mixed = language in ("Telugu + English", "Telugu")
        intro = personality.tutor_start(lesson.title, language)

        if action == "quiz":
            q = lesson.question_telugu_english if is_mixed else lesson.question_english
            body = f"{lesson.title} — Quick Check:\n{q}\n\nHint: {lesson.quiz_hint}"
            return {"reply": body, "resolvedTopic": key, "nextStep": index, "supported": True}

        if action == "example":
            body = f"{lesson.title} — Example:\n\n```\n{lesson.code}\n```\n\nTry modifying a value and predicting the output!"
            return {"reply": body, "resolvedTopic": key, "nextStep": index, "supported": True}

        explanation = lesson.telugu_english if is_mixed else lesson.english
        question = lesson.question_telugu_english if is_mixed else lesson.question_english
        mode_note = "\nNext step: try editing a sample file in Workspace and run Check." if mode == "Mentor" else ""
        text = (
            f"{intro}\n\n"
            f"{lesson.title}\n"
            f"{explanation}\n\n"
            f"```\n{lesson.code}\n```\n\n"
            f"Check: {question}{mode_note}\n"
            '(Say "next" for the next lesson, or "quiz me" to review.)'
        )
        return {"reply": text, "resolvedTopic": key, "nextStep": index, "supported": True}
