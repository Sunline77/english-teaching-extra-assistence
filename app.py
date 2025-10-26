import os
import re
import json
import qrcode
from datetime import datetime
from flask import Flask, request, jsonify, render_template, send_file
from flask_sqlalchemy import SQLAlchemy
from io import BytesIO
import pandas as pd

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///english_learning.db').replace('postgres://', 'postgresql://', 1)
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

# Models
class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    full_name = db.Column(db.String(100), nullable=False)
    class_name = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Exercise(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    questions = db.Column(db.Text)
    created_by = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    time_limit = db.Column(db.Integer)
    share_link = db.Column(db.String(100), unique=True)

class StudentResult(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('student.id'), nullable=False)
    exercise_id = db.Column(db.Integer, db.ForeignKey('exercise.id'), nullable=False)
    score = db.Column(db.Float)
    total_points = db.Column(db.Float)
    answers = db.Column(db.Text)
    completed_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    student = db.relationship('Student', backref=db.backref('results', lazy=True))
    exercise = db.relationship('Exercise', backref=db.backref('results', lazy=True))

# Simple Exercise Processor (không cần python-docx)
class SimpleExerciseProcessor:
    def __init__(self):
        pass
        
    def create_sample_exercise(self, title):
        """Tạo bài tập mẫu - sau này có thể thay bằng form nhập trực tiếp"""
        questions = {
            'multiple_choice': [
                {
                    'question': 'What is your name?',
                    'options': {
                        'A': 'My name is Mai',
                        'B': 'I am 12 years old',
                        'C': 'I live in Hanoi', 
                        'D': 'I like English'
                    },
                    'correct_answer': 'A',
                    'points': 1
                },
                {
                    'question': 'How old are you?',
                    'options': {
                        'A': 'I am fine',
                        'B': 'I am 11 years old',
                        'C': 'My name is Lan',
                        'D': 'Thank you'
                    },
                    'correct_answer': 'B',
                    'points': 1
                }
            ],
            'essay': [
                {
                    'question': 'Write about your family',
                    'points': 2
                },
                {
                    'question': 'What is your favorite subject? Why?',
                    'points': 2
                }
            ]
        }
        return questions

# Routes
@app.route('/')
def home():
    return render_template('teacher_dashboard.html')

@app.route('/student')
def student_interface():
    return render_template('student_quiz.html')

@app.route('/teacher')
def teacher_dashboard():
    return render_template('teacher_dashboard.html')

@app.route('/api/create_exercise', methods=['POST'])
def create_exercise():
    """Tạo bài tập mới (tạm thời dùng mẫu)"""
    try:
        data = request.json
        title = data.get('title', 'Bài tập Tiếng Anh')
        
        processor = SimpleExerciseProcessor()
        questions = processor.create_sample_exercise(title)
        
        share_link = f"exercise_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        
        exercise = Exercise(
            title=title,
            questions=json.dumps(questions, ensure_ascii=False),
            created_by="Teacher",
            share_link=share_link
        )
        
        db.session.add(exercise)
        db.session.commit()
        
        return jsonify({
            'success': True,
            'exercise_id': exercise.id,
            'share_link': exercise.share_link,
            'questions_count': {
                'multiple_choice': len(questions['multiple_choice']),
                'essay': len(questions['essay'])
            }
        })
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/exercise/<share_link>')
def get_exercise(share_link):
    exercise = Exercise.query.filter_by(share_link=share_link).first()
    
    if not exercise:
        return jsonify({'error': 'Không tìm thấy bài tập'}), 404
    
    return jsonify({
        'id': exercise.id,
        'title': exercise.title,
        'questions': json.loads(exercise.questions)
    })

@app.route('/api/submit_answers', methods=['POST'])
def submit_answers():
    try:
        data = request.json
        student_username = data['student_username']
        exercise_id = data['exercise_id']
        answers = data['answers']
        
        student = Student.query.filter_by(username=student_username).first()
        if not student:
            student = Student(
                username=student_username, 
                full_name=student_username,
                class_name=data.get('class_name', '')
            )
            db.session.add(student)
            db.session.commit()
        
        exercise = Exercise.query.get(exercise_id)
        if not exercise:
            return jsonify({'success': False, 'error': 'Bài tập không tồn tại'})
        
        questions = json.loads(exercise.questions)
        score_result = calculate_score(questions, answers)
        
        result = StudentResult(
            student_id=student.id,
            exercise_id=exercise_id,
            score=score_result['score'],
            total_points=score_result['total_points'],
            answers=json.dumps(answers, ensure_ascii=False)
        )
        
        db.session.add(result)
        db.session.commit()
        
        return jsonify({
            'success': True,
            'score': score_result['score'],
            'total_points': score_result['total_points'],
            'correct_answers': score_result['correct_answers'],
            'percentage': score_result['percentage']
        })
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

def calculate_score(questions: dict, answers: dict) -> dict:
    score = 0
    total_points = 0
    correct_answers = {}
    
    for i, mc_question in enumerate(questions.get('multiple_choice', [])):
        question_id = f"mc_{i}"
        student_answer = answers.get(question_id)
        correct_answer = mc_question.get('correct_answer', 'A')
        
        question_points = mc_question.get('points', 1)
        total_points += question_points
        
        if student_answer == correct_answer:
            score += question_points
            correct_answers[question_id] = {
                'correct': True,
                'student_answer': student_answer,
                'correct_answer': correct_answer
            }
        else:
            correct_answers[question_id] = {
                'correct': False,
                'student_answer': student_answer,
                'correct_answer': correct_answer
            }
    
    for i, essay_question in enumerate(questions.get('essay', [])):
        question_id = f"essay_{i}"
        total_points += essay_question.get('points', 2)
        correct_answers[question_id] = {
            'type': 'essay',
            'student_answer': answers.get(question_id, ''),
            'needs_review': True
        }
    
    percentage = (score / total_points * 100) if total_points > 0 else 0
    
    return {
        'score': score,
        'total_points': total_points,
        'correct_answers': correct_answers,
        'percentage': round(percentage, 1)
    }

@app.route('/api/exercises')
def get_exercises():
    exercises = Exercise.query.order_by(Exercise.created_at.desc()).all()
    return jsonify([{
        'id': ex.id,
        'title': ex.title,
        'created_at': ex.created_at.isoformat(),
        'share_link': ex.share_link,
        'questions_count': len(json.loads(ex.questions)['multiple_choice']) + len(json.loads(ex.questions)['essay'])
    } for ex in exercises])

@app.route('/api/results')
def get_results():
    results = StudentResult.query.join(Student).join(Exercise).order_by(StudentResult.completed_at.desc()).all()
    
    return jsonify([{
        'id': result.id,
        'student_name': result.student.full_name,
        'class_name': result.student.class_name,
        'exercise_title': result.exercise.title,
        'score': result.score,
        'total_points': result.total_points,
        'completed_at': result.completed_at.isoformat(),
        'percentage': round((result.score / result.total_points * 100), 1) if result.total_points > 0 else 0
    } for result in results])

@app.route('/api/dashboard_stats')
def get_dashboard_stats():
    total_students = Student.query.count()
    total_exercises = Exercise.query.count()
    total_submissions = StudentResult.query.count()
    
    results = StudentResult.query.all()
    average_score = 0
    if results:
        total_percentage = sum([(r.score / r.total_points * 100) for r in results if r.total_points > 0])
        average_score = round(total_percentage / len(results), 1)
    
    return jsonify({
        'total_students': total_students,
        'total_exercises': total_exercises,
        'total_submissions': total_submissions,
        'average_score': average_score
    })

@app.route('/api/export_results')
def export_results():
    results = StudentResult.query.join(Student).join(Exercise).all()
    
    data = []
    for result in results:
        data.append({
            'Tên học sinh': result.student.full_name,
            'Lớp': result.student.class_name or 'Chưa có',
            'Bài tập': result.exercise.title,
            'Điểm': f"{result.score}/{result.total_points}",
            'Tỷ lệ': f"{(result.score/result.total_points*100):.1f}%" if result.total_points > 0 else "0%",
            'Thời gian nộp': result.completed_at.strftime('%d/%m/%Y %H:%M')
        })
    
    df = pd.DataFrame(data)
    output = BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Kết quả học sinh')
    
    output.seek(0)
    
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=f'ket_qua_hoc_sinh_{datetime.now().strftime("%Y%m%d")}.xlsx'
    )

@app.before_request
def create_tables():
    db.create_all()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)