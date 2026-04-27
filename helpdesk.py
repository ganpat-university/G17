"""
Help Desk Blueprint for CrediPredict
Handles FAQ, Chatbot, and Ticket System
"""

from flask import Blueprint, render_template, request, jsonify
from database import get_connection
import os
import re
import random
import string
import requests
from datetime import datetime, timedelta

helpdesk = Blueprint('helpdesk', __name__)

# ─── Ticket ID Generator ───────────────────────────────────────────────────────

def generate_ticket_id():
    """Generate a real-world looking ticket ID like RIQ-2026-AB34X"""
    year = datetime.now().year
    letters = ''.join(random.choices(string.ascii_uppercase, k=2))
    numbers = ''.join(random.choices(string.digits, k=2))
    last = random.choice(string.ascii_uppercase)
    return f"RIQ-{year}-{letters}{numbers}{last}"

# ─── Email Validator ───────────────────────────────────────────────────────────

def is_valid_email(email):
    """Validate real-world email format"""
    pattern = r'^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$'
    if not re.match(pattern, email):
        return False
    # Block fake/disposable domains
    blocked = ['test.com', 'fake.com', 'example.com', 'mailinator.com', 'tempmail.com','abc.com']
    domain = email.split('@')[1].lower()
    if domain in blocked:
        return False
    return True

# ─── Rate Limit Check ──────────────────────────────────────────────────────────

def check_rate_limit(email):
    """Allow max 2 tickets per email per hour"""
    try:
        conn = get_connection()
        if not conn:
            return True  # Allow if DB fails
        cursor = conn.cursor()
        one_hour_ago = datetime.now() - timedelta(hours=1)
        cursor.execute("""
            SELECT COUNT(*) FROM ticket_rate_limit
            WHERE email = %s AND submitted_at >= %s
        """, (email, one_hour_ago))
        count = cursor.fetchone()[0]
        cursor.close()
        conn.close()
        return count < 2  # True = allowed
    except Exception as e:
        print(f"Rate limit check error: {e}")
        return True

def record_ticket_submission(email):
    """Record ticket submission for rate limiting"""
    try:
        conn = get_connection()
        if not conn:
            return
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO ticket_rate_limit (email, submitted_at)
            VALUES (%s, %s)
        """, (email, datetime.now()))
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Rate limit record error: {e}")

# ─── Default FAQs ─────────────────────────────────────────────────────────────

DEFAULT_FAQS = [
    {
        "question": "How does CrediPredict assess my credit eligibility?",
        "answer": "CrediPredict uses an ensemble of machine learning models trained on real credit data. It analyzes factors like your income, age, employment history, family size, assets, and education to calculate a risk probability score. Based on this score, it recommends Approved, Manual Review, or Rejected."
    },
    {
        "question": "What factors affect my credit assessment result?",
        "answer": "Key factors include: Annual income, Years of employment, Age, Number of dependents, Property and vehicle ownership, Education level, Family status, and Housing type. Stable employment and higher income generally improve your score."
    },
    {
        "question": "Is my personal data stored or shared?",
        "answer": "CrediPredict stores only anonymous financial features for model improvement purposes. No personally identifiable information like your name, phone number, or address is stored. Your data is never sold or shared with third parties."
    },
    {
        "question": "What does MANUAL REVIEW mean?",
        "answer": "Manual Review means your application has moderate risk factors that require additional human verification. It is neither fully approved nor rejected. You may need to provide additional documentation such as income proof, bank statements, or employment verification."
    },
    {
        "question": "How accurate is the assessment?",
        "answer": "Our ensemble model achieves approximately 91.9% accuracy. The model is deliberately conservative — it prioritizes catching high-risk applicants to protect lenders, which means some borderline cases may be flagged for review even if they are low risk."
    },
    {
        "question": "Can I reapply after being rejected?",
        "answer": "Yes. We recommend waiting at least 6 months and working on improving your financial profile — increasing income, building employment history, or acquiring assets. You can then reapply for a fresh assessment."
    },
    {
        "question": "What is the Bulk Assessment feature?",
        "answer": "Bulk Assessment is designed for bank employees and financial institutions. It allows uploading a CSV file with multiple applicant records and receiving instant risk assessments for all of them at once. Download our CSV template to format your data correctly."
    },
    {
        "question": "How do I track my support ticket?",
        "answer": "After submitting a ticket, you receive a unique Ticket ID (e.g. RIQ-2026-AB34X). To check your ticket status, go to Help Desk, click 'View Ticket Status', and enter your Ticket ID along with the email you used to submit it."
    }
]

# ─── Chatbot ──────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a helpful support assistant for CrediPredict, an AI-powered credit eligibility assessment platform.

CrediPredict helps individuals check their credit eligibility and allows bank employees to assess multiple applications via CSV upload.

You can ONLY answer questions related to:
- How credit assessment works
- What factors affect credit scores
- How to use the platform (single/batch prediction)
- Understanding assessment results (Approved, Manual Review, Rejected)
- How to submit and track support tickets
- Data privacy and security
- Technical issues with the platform

If someone asks anything unrelated to CrediPredict or credit assessment, politely decline and redirect them to relevant topics.

Keep answers concise, helpful, and professional. Do not reveal any internal system details, model architecture, database structure, API keys, or any sensitive project information."""


def get_chatbot_response(user_message):
    """Get chatbot response using comprehensive rule-based system with HF fallback"""
    hf_token = os.getenv('HF_API_TOKEN')
    msg = user_message.lower().strip()

    # ── Greetings ──────────────────────────────────────────────────────────────
    if any(w in msg for w in ['hello', 'hi', 'hey', 'good morning', 'good afternoon', 'good evening', 'greetings', 'howdy']):
        return "Hello! 👋 I'm the CrediPredict support assistant. I can help you with credit assessments, understanding your results, bulk uploads, or support tickets. What would you like to know?"

    # ── What is CrediPredict ───────────────────────────────────────────────────
    if any(w in msg for w in ['what is credipredict', 'what is this', 'what does this do', 'about credipredict', 'what is credit predict', 'tell me about']):
        return "CrediPredict is an AI-powered credit eligibility assessment platform. It uses machine learning models to analyze your financial profile and instantly tells you whether your credit application is likely to be Approved, sent for Manual Review, or Rejected — without affecting your actual credit score."

    # ── How prediction / result works ─────────────────────────────────────────
    if any(w in msg for w in ['how my result', 'how result', 'how is it predicted', 'how prediction work', 'how does it work', 'how does the model', 'how is my score', 'predict my', 'how is assessment done', 'how assessment work', 'how does assessment', 'how does credipredict']):
        return "CrediPredict uses an ensemble of 3 machine learning models (XGBoost classifiers) trained on real credit data. When you fill the form, it analyzes your income, age, employment years, family size, assets, and education to calculate a risk probability score. If the risk is low, you get Approved. If moderate, it goes to Manual Review. If high, it gets Rejected."

    # ── Negative / rejected result ─────────────────────────────────────────────
    if any(w in msg for w in ['result was negative', 'got rejected', 'my application rejected', 'why rejected', 'why was i rejected', 'result is bad', 'bad result', 'negative result', 'declined', 'not approved', 'application denied', 'why denied']):
        return "A rejection means the model detected a high credit risk based on your profile. Common reasons include low income (below ₹1,00,000), limited employment history (less than 2 years), young age with no credit history, or high number of dependents. You can improve your profile over 6 months and reapply. Would you like to know what specific factors you can improve?"

    # ── What affects result / factors ─────────────────────────────────────────
    if any(w in msg for w in ['what factor', 'what affect', 'affect my result', 'affect result', 'affect my score', 'affect approval', 'impact my result', 'influence result', 'what influence', 'low income affect', 'income affect', 'age affect', 'employment affect', 'what determine']):
        return "The key factors that affect your credit assessment are: (1) Annual Income — higher income reduces risk, (2) Employment Years — more stable employment is better, (3) Age — mature applicants with history are preferred, (4) Number of Children — more dependents increases financial burden, (5) Property/Car Ownership — assets improve your profile, (6) Education Level — higher education is a positive indicator, (7) Family Status and Housing Type. Improving any of these can change your result."

    # ── Income specifically ────────────────────────────────────────────────────
    if any(w in msg for w in ['low income', 'income too low', 'income not enough', 'minimum income', 'income requirement', 'how much income', 'income needed']):
        return "Income is one of the strongest factors in credit assessment. Our model considers income below ₹1,00,000 as a risk indicator. If your income is low, it doesn't automatically reject you — the model considers all factors together. You can compensate with strong employment history, property ownership, or higher education."

    # ── Approved result ────────────────────────────────────────────────────────
    if any(w in msg for w in ['got approved', 'result approved', 'application approved', 'what does approved mean', 'approved mean', 'i am approved']):
        return "Congratulations! An Approved result means your financial profile meets the credit eligibility criteria. You have a low risk score based on your income, employment, assets, and other factors. This is an assessment result — you can use this to apply for credit cards or loans at financial institutions with confidence."

    # ── Manual Review ──────────────────────────────────────────────────────────
    if any(w in msg for w in ['manual review', 'what is review', 'review mean', 'under review', 'review result', 'review status', 'what does review mean']):
        return "Manual Review means your application has a moderate risk score — not high enough to reject, but not low enough to auto-approve. A bank officer would look at your application more closely. You may be asked to provide additional documents like bank statements, salary slips, or employment verification letters."

    # ── Reapply ────────────────────────────────────────────────────────────────
    if any(w in msg for w in ['reapply', 'apply again', 'try again', 'when can i apply', 'can i reapply', 'second chance', 'appeal', 'retry']):
        return "Yes, you can reapply anytime! We recommend waiting at least 6 months if you were rejected, and using that time to: increase your income, build a longer employment history, reduce dependents if possible, or acquire property/assets. Each new assessment is completely fresh and independent."

    # ── Data Privacy ───────────────────────────────────────────────────────────
    if any(w in msg for w in ['data', 'privacy', 'store', 'stored', 'safe', 'secure', 'personal info', 'data shared', 'who can see', 'data protection', 'confidential', 'my information']):
        return "CrediPredict takes privacy seriously. We only store anonymous financial features (income, age, employment) for model improvement — no names, emails, phone numbers, or identity information. Your data is never sold or shared with third parties. Individual assessment results are shown only on your screen and not linked to any identity."

    # ── Batch / CSV / Bank employees ──────────────────────────────────────────
    if any(w in msg for w in ['batch', 'csv', 'bulk', 'multiple application', 'upload file', 'bank employee', 'many applicant', 'file upload', 'analytics']):
        return "The Bulk Assessment feature is designed for bank employees and financial institutions. You can upload a CSV file with multiple applicant records and get instant risk assessments for all of them at once. Go to the Analytics page and download our CSV template first to ensure your data is in the correct format."

    # ── Ticket submission ──────────────────────────────────────────────────────
    if any(w in msg for w in ['submit ticket', 'raise ticket', 'create ticket', 'new ticket', 'open ticket', 'file complaint', 'file issue', 'report issue', 'contact support', 'need help']):
        return "To submit a support ticket, go to the Support Ticket tab on this Help Desk page. Enter your email address, a subject describing your issue, and a detailed description. After submitting, you'll receive a unique Ticket ID (like RIQ-2026-AB34X). Save this ID to track your ticket status later."

    # ── Ticket tracking / status ───────────────────────────────────────────────
    if any(w in msg for w in ['track ticket', 'ticket status', 'check ticket', 'view ticket', 'my ticket', 'ticket id', 'follow up ticket', 'update on ticket']):
        return "To check your ticket status, go to the Support Ticket tab and click 'View Ticket Status'. Enter your Ticket ID (e.g. RIQ-2026-AB34X) and the email address you used when submitting. You'll see whether your ticket is Open, In Progress, or Resolved, along with any admin reply."

    # ── Accuracy / model reliability ──────────────────────────────────────────
    if any(w in msg for w in ['accurate', 'accuracy', 'reliable', 'trust', 'correct', 'how good', 'model performance', 'how reliable', 'can i trust']):
        return "Our ensemble model achieves approximately 91.9% accuracy on test data. The model is deliberately conservative — it prioritizes catching high-risk applicants to protect lenders. This means some borderline applicants may get flagged for review even if they are good candidates. The assessment is for guidance only and does not affect your actual credit score."

    # ── Credit score impact ────────────────────────────────────────────────────
    if any(w in msg for w in ['credit score', 'cibil', 'credit report', 'affect credit', 'hard inquiry', 'soft inquiry', 'impact score']):
        return "CrediPredict is a credit eligibility assessment tool — not an actual credit application. Using our platform has absolutely no impact on your real credit score or CIBIL report. We do not perform any credit bureau inquiries. You can check your eligibility as many times as you like without any risk."

    # ── How to use the form ────────────────────────────────────────────────────
    if any(w in msg for w in ['how to fill', 'how to use', 'fill form', 'what to enter', 'which field', 'form help', 'form guidance', 'how to apply', 'start assessment']):
        return "To use CrediPredict, click on 'Assessment' in the top navigation. Fill in your personal details: gender, age, family status, number of children, education level, income type, annual income, years of employment, car/property ownership, housing type, and occupation. Click Submit to get your instant result."

    # ── Result not matching / wrong result ────────────────────────────────────
    if any(w in msg for w in ['wrong result', 'incorrect result', 'unfair result', 'result seems wrong', 'disagree with result', 'result not correct', 'result is wrong']):
        return "If you believe your result is incorrect, please note that our model is based on statistical patterns and may not capture every individual situation perfectly. The result is a guidance indicator, not a final decision. We recommend submitting a support ticket with details of your concern so our team can look into it."

    # ── Improve profile / tips ────────────────────────────────────────────────
    if any(w in msg for w in ['improve', 'better result', 'increase chances', 'how to get approved', 'tips', 'suggestion', 'what should i do', 'how to improve']):
        return "Here are the top ways to improve your credit assessment result: (1) Increase your annual income or add additional income sources, (2) Build longer employment history — at least 2-3 years with the same employer, (3) Acquire assets like property or a vehicle, (4) Reduce number of financial dependents, (5) Higher education qualifications help, (6) Stable family status and housing situation are positive indicators."

    # ── Goodbye ───────────────────────────────────────────────────────────────
    if any(w in msg for w in ['bye', 'goodbye', 'see you', 'take care', 'done', 'no more questions', 'that is all', "that's all"]):
        return "Thank you for using CrediPredict! If you have more questions in the future, feel free to come back. Good luck with your credit assessment! 😊"

    # ── Thanks ────────────────────────────────────────────────────────────────
    if any(w in msg for w in ['thank', 'thanks', 'appreciate', 'helpful', 'great', 'awesome', 'perfect']):
        return "You're welcome! 😊 I'm happy I could help. Feel free to ask if you have any other questions about CrediPredict."

    # ── Try Hugging Face API if token available ────────────────────────────────
    if hf_token and hf_token != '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':
        try:
            prompt = f"{SYSTEM_PROMPT}\n\nUser: {user_message}\nAssistant:"
            response = requests.post(
                "https://api-inference.huggingface.co/models/microsoft/DialoGPT-medium",
                headers={"Authorization": f"Bearer {hf_token}"},
                json={"inputs": prompt[:500]},
                timeout=8
            )
            if response.status_code == 200:
                result = response.json()
                if isinstance(result, list) and len(result) > 0:
                    text = result[0].get('generated_text', '').replace(prompt, '').strip()
                    if text and len(text) > 10:
                        return text
        except Exception as e:
            print(f"HF API error: {e}")

    # ── Smart default fallback ─────────────────────────────────────────────────
    return ("I'm here to help with CrediPredict-related questions. You can ask me about:\n"
            "• How your credit result is calculated\n"
            "• What factors affect your assessment\n"
            "• Understanding Approved / Rejected / Manual Review\n"
            "• How to improve your profile\n"
            "• Submitting or tracking a support ticket\n"
            "• Data privacy and security\n\n"
            "Could you rephrase your question so I can help better?")


# ─── Routes ───────────────────────────────────────────────────────────────────

@helpdesk.route('/helpdesk')
def helpdesk_page():
    """Full helpdesk page"""
    faqs = get_faqs()
    return render_template('helpdesk.html', faqs=faqs)


@helpdesk.route('/api/helpdesk/faqs')
def get_faqs_api():
    """API to get FAQs"""
    return jsonify({'faqs': get_faqs()})


def get_faqs():
    """Get FAQs from DB or fallback to defaults"""
    try:
        conn = get_connection()
        if not conn:
            return DEFAULT_FAQS
        cursor = conn.cursor()
        cursor.execute("""
            SELECT question, answer FROM faqs
            WHERE is_active = TRUE
            ORDER BY display_order ASC, id ASC
        """)
        rows = cursor.fetchall()
        cursor.close()
        conn.close()
        if rows:
            return [{'question': r[0], 'answer': r[1]} for r in rows]
        return DEFAULT_FAQS
    except Exception:
        return DEFAULT_FAQS


@helpdesk.route('/api/helpdesk/chat', methods=['POST'])
def chat():
    """Chatbot endpoint"""
    data = request.get_json()
    if not data or not data.get('message'):
        return jsonify({'error': 'No message provided'}), 400
    user_message = data['message'].strip()
    if len(user_message) > 500:
        return jsonify({'error': 'Message too long'}), 400
    response = get_chatbot_response(user_message)
    return jsonify({'response': response})


@helpdesk.route('/api/helpdesk/submit_ticket', methods=['POST'])
def submit_ticket():
    """Submit a new support ticket"""
    data = request.get_json()

    email = data.get('email', '').strip()
    subject = data.get('subject', '').strip()
    description = data.get('description', '').strip()

    # Validate fields
    if not email or not subject or not description:
        return jsonify({'success': False, 'error': 'All fields are required'}), 400

    if not is_valid_email(email):
        return jsonify({'success': False, 'error': 'Please enter a valid email address'}), 400

    if len(subject) < 5:
        return jsonify({'success': False, 'error': 'Subject must be at least 5 characters'}), 400

    if len(description) < 20:
        return jsonify({'success': False, 'error': 'Description must be at least 20 characters'}), 400

    # Rate limit check
    if not check_rate_limit(email):
        return jsonify({'success': False, 'error': 'You can only submit 2 tickets per hour. Please wait before submitting again.'}), 429

    try:
        conn = get_connection()
        if not conn:
            return jsonify({'success': False, 'error': 'Database connection failed'}), 500

        cursor = conn.cursor()

        # Generate unique ticket ID
        ticket_id = generate_ticket_id()
        # Ensure uniqueness
        for _ in range(5):
            cursor.execute("SELECT id FROM tickets WHERE ticket_id = %s", (ticket_id,))
            if not cursor.fetchone():
                break
            ticket_id = generate_ticket_id()

        cursor.execute("""
            INSERT INTO tickets (ticket_id, email, subject, description, status)
            VALUES (%s, %s, %s, %s, 'Open')
        """, (ticket_id, email, subject, description))

        record_ticket_submission(email)
        conn.commit()
        cursor.close()
        conn.close()

        return jsonify({
            'success': True,
            'ticket_id': ticket_id,
            'message': f'Ticket submitted successfully! Your Ticket ID is {ticket_id}'
        })

    except Exception as e:
        print(f"Ticket submission error: {e}")
        return jsonify({'success': False, 'error': 'Failed to submit ticket. Please try again.'}), 500


@helpdesk.route('/api/helpdesk/view_ticket', methods=['POST'])
def view_ticket():
    """View ticket status by ID and email"""
    data = request.get_json()

    ticket_id = data.get('ticket_id', '').strip().upper()
    email = data.get('email', '').strip()

    if not ticket_id or not email:
        return jsonify({'success': False, 'error': 'Ticket ID and email are required'}), 400

    if not is_valid_email(email):
        return jsonify({'success': False, 'error': 'Please enter a valid email address'}), 400

    try:
        conn = get_connection()
        if not conn:
            return jsonify({'success': False, 'error': 'Database connection failed'}), 500

        cursor = conn.cursor()
        cursor.execute("""
            SELECT ticket_id, subject, description, status, admin_reply, created_at, updated_at
            FROM tickets
            WHERE ticket_id = %s AND email = %s
        """, (ticket_id, email))

        row = cursor.fetchone()
        cursor.close()
        conn.close()

        if not row:
            return jsonify({'success': False, 'error': 'No ticket found with this ID and email combination'}), 404

        return jsonify({
            'success': True,
            'ticket': {
                'ticket_id': row[0],
                'subject': row[1],
                'description': row[2],
                'status': row[3],
                'admin_reply': row[4],
                'created_at': row[5].strftime('%d %b %Y, %I:%M %p') if row[5] else None,
                'updated_at': row[6].strftime('%d %b %Y, %I:%M %p') if row[6] else None,
            }
        })

    except Exception as e:
        print(f"View ticket error: {e}")
        return jsonify({'success': False, 'error': 'Failed to fetch ticket. Please try again.'}), 500