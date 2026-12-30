"""Fills an empty database.

    python manage.py seed          the ten topics (safe to run again, safe in production)
    python manage.py seed --demo   also sample people, questions and answers, for development

The sample procedures are illustrations, not official information, and the sample
accounts share one well-known password: `--demo` refuses to run unless DEBUG is true.
"""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from baza.models import (
    Answer,
    AnswerConfirmation,
    AnswerVote,
    Category,
    Notification,
    Question,
    QuestionVote,
    Reply,
    Report,
    Tag,
    User,
)

TOPICS = [
    ("IDs & Documents", "National ID, passport, certificates"),
    ("Business & Taxes", "Registering a company, RRA, permits"),
    ("Land & Housing", "Land titles, renting, building permits"),
    ("Driving & Transport", "Driving licence, vehicles, public transport"),
    ("Education", "Schools, universities, scholarships"),
    ("Health", "Health insurance, hospitals, clinics"),
    ("Jobs & Work", "Finding work, contracts, work permits"),
    ("Banking & Money", "Accounts, mobile money, loans"),
    ("Immigration & Visas", "Visas, residence permits"),
    ("Everyday Life", "Utilities, internet, moving around"),
]

# The same topics, in the same order: (name, description).
TOPICS_RW = [
    ("Indangamuntu n’ibyangombwa", "Indangamuntu, pasiporo, ibyemezo"),
    ("Ubucuruzi n’imisoro", "Kwandikisha ikigo, RRA, impushya"),
    ("Ubutaka n’imiturire", "Ibyangombwa by’ubutaka, gukodesha, impushya zo kubaka"),
    ("Imodoka n’ingendo", "Uruhushya rwo gutwara, ibinyabiziga, imodoka rusange"),
    ("Uburezi", "Amashuri, kaminuza, buruse"),
    ("Ubuzima", "Ubwishingizi bw’ubuzima, ibitaro, ibigo nderabuzima"),
    ("Akazi n’umurimo", "Gushaka akazi, amasezerano, impushya zo gukora"),
    ("Banki n’amafaranga", "Konti, mobile money, inguzanyo"),
    ("Viza, abinjira n’abasohoka", "Viza, impushya zo gutura"),
    ("Ubuzima bwa buri munsi", "Amazi, amashanyarazi, interineti, ingendo"),
]
TOPICS_FR = [
    ("Identité et documents", "Carte d'identité, passeport, certificats"),
    ("Entreprises et impôts", "Créer une société, RRA, autorisations"),
    ("Terres et logement", "Titres fonciers, location, permis de construire"),
    ("Conduite et transport", "Permis de conduire, véhicules, transports publics"),
    ("Éducation", "Écoles, universités, bourses"),
    ("Santé", "Assurance maladie, hôpitaux, centres de santé"),
    ("Emploi et travail", "Trouver un emploi, contrats, permis de travail"),
    ("Banque et argent", "Comptes, mobile money, prêts"),
    ("Immigration et visas", "Visas, permis de séjour"),
    ("Vie quotidienne", "Eau, électricité, internet, déplacements"),
]

DEMO_PASSWORD = "password123"


def ago(hours):
    return timezone.now() - timedelta(hours=hours)


def month_label(months_back):
    moment = timezone.now()
    year, month = moment.year, moment.month - months_back
    while month <= 0:
        year, month = year - 1, month + 12
    names = "January February March April May June July August September October November December".split()
    return f"{names[month - 1]} {year}"


def guide(where="", steps=(), documents=(), cost="", duration="", notes="", done=""):
    """The same HTML the frontend's guide form writes (src/utils/procedure.js)."""
    parts = []
    if where:
        parts.append(f"<h3>Where to go</h3><p>{where}</p>")
    parts.append("<h3>Steps</h3><ol>" + "".join(f"<li>{step}</li>" for step in steps) + "</ol>")
    if documents:
        parts.append("<h3>Documents to bring</h3><ul>" + "".join(f"<li>{doc}</li>" for doc in documents) + "</ul>")
    if cost:
        parts.append(f"<h3>Cost</h3><p>{cost}</p>")
    if duration:
        parts.append(f"<h3>How long it takes</h3><p>{duration}</p>")
    if notes:
        parts.append(f"<h3>Good to know</h3><p>{notes}</p>")
    if done:
        parts.append(f"<p><em>Based on my experience in {done}.</em></p>")
    return "".join(parts)


class Command(BaseCommand):
    help = "Creates the topics; with --demo also sample data for development."

    def add_arguments(self, parser):
        parser.add_argument("--demo", action="store_true", help="Add sample people, questions and answers.")

    @transaction.atomic
    def handle(self, *args, demo=False, **options):
        for position, (name, description) in enumerate(TOPICS, start=1):
            topic, _ = Category.objects.update_or_create(
                name=name, defaults={"description": description, "position": position}
            )
            # Only what is missing: a translation corrected on the staff site is kept.
            name_rw, description_rw = TOPICS_RW[position - 1]
            name_fr, description_fr = TOPICS_FR[position - 1]
            topic.name_rw = topic.name_rw or name_rw
            topic.name_fr = topic.name_fr or name_fr
            topic.description_rw = topic.description_rw or description_rw
            topic.description_fr = topic.description_fr or description_fr
            topic.save()
        self.stdout.write(f"{Category.objects.count()} topics are in place.")
        if not demo:
            return

        if not settings.DEBUG:
            raise CommandError("--demo creates accounts with a known password. It only runs with DEBUG=true.")
        if Question.objects.exists():
            raise CommandError("There are already questions here. --demo only fills an empty database.")
        self.demo()
        self.stdout.write(f"Sample data added. Log in with demo@bazarwanda.test / {DEMO_PASSWORD}")

    def demo(self):
        def person(name, email, bio, days, **extra):
            return User.objects.create_user(
                email=email, password=DEMO_PASSWORD, name=name, bio=bio, created_at=ago(24 * days), **extra
            )

        demo = person("Demo User", "demo@bazarwanda.test", "Testing Baza Rwanda.", 200)
        aline = person(
            "Aline Uwase", "aline@bazarwanda.test", "Small business owner in Kigali.", 400, website="example.rw"
        )
        eric = person(
            "Eric Habimana",
            "eric@bazarwanda.test",
            "Accountant. I answer tax questions.",
            320,
            verification_type="professional",
            verification_label="Accountant",
        )
        desk = person(
            "Service Desk (sample)",
            "desk@bazarwanda.test",
            "Sample official account.",
            100,
            verification_type="institution",
        )
        admin = person("Admin", "admin@bazarwanda.test", "", 500, is_moderator=True, is_staff=True, is_superuser=True)

        topic = {category.position: category for category in Category.objects.all()}

        def ask(author, position, title, body, tags, hours, up=(), down=(), language="en"):
            question = Question.objects.create(
                author=author,
                category=topic[position],
                title=title,
                body=body,
                language=language,
                created_at=ago(hours),
            )
            question.tags.set([Tag.objects.get_or_create(name=tag)[0] for tag in tags])
            QuestionVote.objects.bulk_create(
                [QuestionVote(question=question, user=user, value=1) for user in up]
                + [QuestionVote(question=question, user=user, value=-1) for user in down]
            )
            return question

        q1 = ask(
            aline,
            1,
            "How do I replace a lost national ID?",
            "I lost my ID last week in Nyabugogo. Where do I start, and do I need to report it to the police first?",
            ["id", "irembo"],
            5,
            up=[demo, eric, desk],
        )
        q2 = ask(
            eric,
            2,
            "What are the steps to register a small company?",
            "I want to register a small shop as a company. Can I do everything online, and how long does it take?",
            ["rdb", "business"],
            30,
            up=[demo, aline],
        )
        q3 = ask(
            demo,
            4,
            "How do I book the provisional driving licence test?",
            "Is the booking done online? How early should I book to get a date in Kigali?",
            ["driving", "kigali"],
            52,
            up=[aline],
        )
        q4 = ask(
            aline,
            3,
            "Which documents do I need to transfer a land title after buying a plot?",
            "The seller and I have signed the sale agreement.\nWhat else do we need, and do we both have to be present?",
            ["land", "title"],
            80,
            up=[demo, eric, desk, admin],
            down=[aline],
        )
        ask(eric, 6, "How does a family join community health insurance?", "", ["insurance"], 100)
        q6 = ask(
            demo,
            2,
            "Do freelancers need to register for taxes?",
            "I do design work for clients abroad and get paid by bank transfer. What am I expected to declare?",
            ["rra", "freelance"],
            130,
            up=[aline, eric],
        )
        q7 = ask(
            aline,
            10,
            "How do I get a new electricity meter connected to a house?",
            "The house is newly built, in Bugesera. Who do I contact and what do they ask for?",
            ["electricity"],
            170,
            up=[demo],
        )
        q8 = ask(
            eric,
            9,
            "Can a visitor extend a tourist visa from inside Rwanda?",
            "",
            ["visa"],
            260,
            up=[demo, aline, desk],
        )

        ask(demo, 1, "Nabona nte icyemezo cy'amavuko?", "", ["irembo"], 280, language="rw")
        ask(eric, 5, "Comment demander une bourse d'études ?", "", ["bourse"], 300, language="fr")

        def answer(question, author, body, hours, up=(), district=""):
            created = Answer.objects.create(
                question=question, author=author, body=body, district=district, created_at=ago(hours)
            )
            AnswerVote.objects.bulk_create([AnswerVote(answer=created, user=user, value=1) for user in up])
            return created

        a1 = answer(
            q1,
            desk,
            guide(
                where="Online, then the office named in your confirmation message",
                steps=[
                    "Report the loss and keep the document you are given.",
                    "Apply for a replacement online and pay the fee.",
                    "Collect the new ID at the office named in the confirmation message.",
                ],
                documents=["The loss report", "The payment confirmation message"],
                cost="Sample value",
                duration="Sample value",
                notes="Sample answer for development. Take the confirmation message with you when you collect.",
                done=month_label(1),
            ),
            4,
            up=[demo, aline, eric],
        )
        AnswerConfirmation.objects.bulk_create(
            [AnswerConfirmation(answer=a1, user=user, created_at=ago(3)) for user in (aline, eric)]
        )
        a1.last_confirmed_at = ago(3)
        a1.save(update_fields=["last_confirmed_at"])

        a2 = answer(
            q1,
            eric,
            "<p>I did this in <strong>March</strong>. The collection took longer than the application, so apply early if you need the ID for travel.</p>",
            2,
            up=[aline],
        )
        Reply.objects.create(answer=a2, author=aline, body="Thank you, that helps.", created_at=ago(1))
        answer(
            q2,
            aline,
            "<p>I registered mine online. You choose a company name, fill in the shareholders and upload ID copies. I received the certificate by email.</p>",
            20,
            up=[demo, eric],
        )
        answer(
            q4,
            eric,
            guide(
                where="Your sector land office",
                steps=[
                    "Have the sale agreement notarised.",
                    "Buyer and seller submit the transfer request together.",
                    "Collect the new title when you are notified.",
                ],
                documents=["The notarised sale agreement", "ID copies of buyer and seller", "The original land title"],
                notes="Ask the land office to confirm the list before you go.",
                done=month_label(26),
            ),
            60,
            up=[demo, aline],
        )
        answer(
            q6,
            eric,
            "<p>In my experience, yes: income is declared even when the client is abroad. Speak to the tax office or an accountant about your exact case.</p>",
            90,
            up=[demo],
        )
        a6 = answer(
            q8,
            aline,
            "<p>A friend extended hers online before the first visa expired. Apply well before the last day.</p>",
            200,
        )
        answer(
            q3,
            aline,
            "<p>Booking is online. Dates in Kigali fill up quickly, other districts often have earlier dates.</p>",
            40,
            up=[demo],
        )

        answer(
            q3,
            eric,
            guide(
                where="Online, then the test centre",
                steps=["Book a date online.", "Take the test at the centre on your confirmation."],
                notes="Sample answer for development.",
                done=month_label(2),
            ),
            30,
            district="musanze",
        )

        Report.objects.create(
            answer=a6,
            reporter=demo,
            reason="wrong",
            details="This changed, the extension is now requested in person.",
            created_at=ago(30),
        )
        Report.objects.create(answer=a6, reporter=eric, reason="wrong", created_at=ago(12))
        Report.objects.create(
            question=q7, reporter=eric, reason="private", details="Sample report for development.", created_at=ago(50)
        )

        topic[10].followers.add(demo)
        Notification.objects.create(user=demo, type="answer", actor=aline, question=q3, created_at=ago(40), read=True)
        Notification.objects.create(user=demo, type="answer", actor=eric, question=q6, created_at=ago(90), read=True)
        Notification.objects.create(
            user=demo, type="question", actor=aline, question=q7, category=topic[10], created_at=ago(170)
        )
