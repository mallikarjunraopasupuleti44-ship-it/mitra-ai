import Foundation

struct LessonStep {
    let title: String
    let english: String
    let teluguEnglish: String
    let code: String
    let questionEnglish: String
    let questionTeluguEnglish: String
    let quizHint: String
}

enum Tutor {
    static let modes = PersonalityEngine.modes
    static let languages = PersonalityEngine.languages

    static let supportedTopics = ["java", "java loops", "python", "swift", "arrays", "git"]

    private static let javaLessons: [LessonStep] = [
        LessonStep(
            title: "Java Basics & Program Structure",
            english: "In Java, every program lives inside a class, and execution begins inside the main method. Variables have explicit types like int, double, and String.",
            teluguEnglish: "Java lo prathi program oka class lopala untundi. Program run ayinappudu main method nunchi start avuthundi. int, String lanti data types mundhe cheppali.",
            code: """
            public class HelloMitra {
                public static void main(String[] args) {
                    String name = "Mitra";
                    int level = 2;
                    System.out.println("Hello " + name + " v" + level);
                }
            }
            """,
            questionEnglish: "What will System.out.println print if level changes to 3?",
            questionTeluguEnglish: "level ni 3 ki marchithe screen meeda em print avuthundi?",
            quizHint: "It prints: Hello Mitra v3"
        ),
        LessonStep(
            title: "Java Loops (for & while)",
            english: "A loop repeats a block of code while a condition stays true. Use a for loop when you know the count, and a while loop when waiting for a condition.",
            teluguEnglish: "Loop ante oka pani malli malli cheyadam. Condition nijam ayinantha varaku code repeat avuthundi. Enni saarlu telisthe for loop, lekapothe while loop vadatham.",
            code: """
            for (int i = 1; i <= 3; i++) {
                System.out.println("Step " + i);
            }
            """,
            questionEnglish: "What numbers does this loop print, and when does it stop?",
            questionTeluguEnglish: "Ee loop 1 nunchi 3 varaku em print chesthundi? i = 4 ayinappudu enduku aagipothundi?",
            quizHint: "It prints Step 1, Step 2, Step 3 and stops when i becomes 4 because 4 <= 3 is false."
        ),
        LessonStep(
            title: "Java Arrays & Methods",
            english: "An array stores fixed-size values of the same type accessed by 0-based index. Methods organize reusable logic with inputs and a return type.",
            teluguEnglish: "Array lo same type values ni index (0 nunchi start) tho save cheyachu. Method ante oka pani chese reusable code block.",
            code: """
            int[] scores = {85, 92, 78};
            System.out.println("First: " + scores[0]);
            """,
            questionEnglish: "What index gets the value 78 in scores?",
            questionTeluguEnglish: "scores array lo 78 ravali ante index entha ivvali?",
            quizHint: "Index 2 (scores[2]), because array indices start at 0."
        )
    ]

    private static let pythonLessons: [LessonStep] = [
        LessonStep(
            title: "Python Basics & Variables",
            english: "Python uses clean indentation instead of braces, and variables automatically infer their type from the value assigned.",
            teluguEnglish: "Python lo curly braces badulu indentation vadatham. Variable ki mundhe type rayalsina avasaram ledu — value batti automatic ga theeskuntundi.",
            code: """
            language = "Python"
            lessons = 3
            print(f"Learning {language} - step {lessons}")
            """,
            questionEnglish: "What happens if you change lessons to lessons + 1 before print?",
            questionTeluguEnglish: "print mundu lessons = lessons + 1 rasthe output em vasthundi?",
            quizHint: "It prints: Learning Python - step 4"
        ),
        LessonStep(
            title: "Python Loops & Functions",
            english: "Use def to define a function and for item in sequence to iterate cleanly over lists or ranges.",
            teluguEnglish: "Function rayadaniki def vadatham. List leda range lo prathi item meeda loop cheyadaniki for vadatham.",
            code: """
            def greet(names):
                for name in names:
                    print("Hi", name)

            greet(["Mitra", "Riya"])
            """,
            questionEnglish: "How many lines will greet([\"Mitra\", \"Riya\"]) print?",
            questionTeluguEnglish: "Ee code run chesthe enni lines print avuthayi?",
            quizHint: "Two lines: Hi Mitra, then Hi Riya."
        )
    ]

    private static let swiftLessons: [LessonStep] = [
        LessonStep(
            title: "Swift Basics (let, var & Optionals)",
            english: "In Swift, prefer let for constants and var for variables. Optionals (?) safely represent values that might be nil.",
            teluguEnglish: "Swift lo marchakoodani values ki let, marchagalam ane values ki var vadatham. Value nil undochu ante Optional (?) vadatham.",
            code: """
            let assistant = "Mitra"
            var tasksCompleted = 1
            tasksCompleted += 1
            print("\\(assistant): \\(tasksCompleted) tasks")
            """,
            questionEnglish: "Why would changing var tasksCompleted to let tasksCompleted fail to compile?",
            questionTeluguEnglish: "var badulu let pedithe tasksCompleted += 1 line enduku error isthundi?",
            quizHint: "Because let creates a constant that cannot be mutated after initialization."
        )
    ]

    private static let gitLessons: [LessonStep] = [
        LessonStep(
            title: "Git Core Workflow",
            english: "Git tracks snapshots of your project. Check modified files with git status, stage with git add, and record a snapshot with git commit.",
            teluguEnglish: "Git mana project changes ni snapshots laaga save chesthundi. git status tho changes chusi, git add tho stage chesi, git commit tho save chestham.",
            code: """
            git status
            git add README.md
            git commit -m "Update project notes"
            """,
            questionEnglish: "Which command shows untracked and modified files without changing anything?",
            questionTeluguEnglish: "Files em change cheyakunda status chupinche command edhi?",
            quizHint: "git status"
        )
    ]

    static func resolveCurriculum(topic: String) -> (key: String, lessons: [LessonStep])? {
        let q = topic.words
        if q.contains("java") {
            return ("java", javaLessons)
        }
        if q.contains("python") {
            return ("python", pythonLessons)
        }
        if q.contains("swift") {
            return ("swift", swiftLessons)
        }
        if q.contains("array") {
            return ("java", [javaLessons[2]])
        }
        if q.contains("git") {
            return ("git", gitLessons)
        }
        return nil
    }

    static func deliver(
        topic: String,
        action: TeachAction,
        currentStep: Int,
        mode: String,
        language: String,
        personality: PersonalityEngine
    ) -> (reply: String, resolvedTopic: String, nextStep: Int, supported: Bool) {
        guard let (key, lessons) = resolveCurriculum(topic: topic) else {
            let msg = language == "Telugu + English"
                ? "Built-in study guide lo ippatiki Java, Python, Swift, Arrays, mariyu Git lessons unnayi. '\(topic)' local curriculum lo ledu — Java leda Python nunchi start cheddama?"
                : "Mitra's built-in offline study curriculum currently covers Java, Python, Swift, Arrays, and Git (without an external LLM). '\(topic)' is not in the local curriculum yet — want to try Java or Python?"
            return (msg, topic, 0, false)
        }

        var index = currentStep
        if key == "java" && topic.words.contains("loop") && action == .explain {
            index = 1
        } else if action == .next {
            index = (currentStep + 1) % lessons.count
        } else if index >= lessons.count || index < 0 {
            index = 0
        }

        let lesson = lessons[index]
        let isMixed = language == "Telugu + English" || language == "Telugu"
        let intro = personality.tutorStart(topic: lesson.title, language: language)

        if action == .quiz {
            let q = isMixed ? lesson.questionTeluguEnglish : lesson.questionEnglish
            let body = "\(lesson.title) — Quick Check:\n\(q)\n\nHint: \(lesson.quizHint)"
            return (body, key, index, true)
        }

        let explanation = isMixed ? lesson.teluguEnglish : lesson.english
        let question = isMixed ? lesson.questionTeluguEnglish : lesson.questionEnglish
        let modeNote = mode == "Mentor" ? "\nNext step: try editing a sample file in Workspace and run Check." : ""

        let text = """
        \(intro)

        \(lesson.title)
        \(explanation)

        ```
        \(lesson.code)
        ```

        Check: \(question)\(modeNote)
        (Say "next" for the next lesson, or "quiz me" to review.)
        """
        return (text, key, index, true)
    }
}
