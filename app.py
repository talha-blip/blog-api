from flask import Flask, request, jsonify, send_from_directory, render_template
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt_identity
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
from flask_cors import CORS
from werkzeug.utils import secure_filename
import os

app = Flask(__name__)

# ---------------- ENV CONFIG ----------------

db_url = os.getenv('DATABASE_URL')
print("DATABASE_URL =", db_url)
if not db_url:
    raise Exception("DATABASE_URL is not set")

# Render PostgreSQL fix
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql://", 1)

jwt_secret = os.getenv('JWT_SECRET_KEY')
if not jwt_secret:
    raise Exception("JWT_SECRET_KEY is not set")

# ---------------- APP CONFIG ----------------

app.config['SQLALCHEMY_DATABASE_URI'] = db_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

app.config['JWT_SECRET_KEY'] = jwt_secret
app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(days=1)

app.config['UPLOAD_FOLDER'] = os.path.join(os.getcwd(), 'uploads')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# ---------------- EXTENSIONS ----------------

db = SQLAlchemy(app)
jwt = JWTManager(app)
CORS(app)
 
class Users(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    username=db.Column(db.String,unique=True,nullable=False)
    email=db.Column(db.String,unique=True,nullable=False)
    password_hash=db.Column(db.String,nullable=False)
    created_at=db.Column(db.DateTime,default=datetime.utcnow,nullable=False)

    posts = db.relationship('Posts', back_populates='user',cascade="all,delete-orphan",passive_deletes=True)
    comments=db.relationship('Comments',back_populates='user',cascade="all,delete-orphan",passive_deletes=True)
    
class Posts(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    title=db.Column(db.String,nullable=False)
    content=db.Column(db.Text,nullable=False)
    author_id=db.Column(db.Integer,db.ForeignKey('users.id',ondelete='CASCADE'),nullable=False)
    created_at=db.Column(db.DateTime,default=datetime.utcnow,nullable=False)
    updated_at=db.Column(db.DateTime,default=datetime.utcnow,onupdate=datetime.utcnow)
    image_url=db.Column(db.String,nullable=True)

    likes = db.relationship('Likes', back_populates='post', cascade="all,delete-orphan")    
    user=db.relationship('Users',back_populates='posts')
    comments=db.relationship('Comments',back_populates='post',cascade="all,delete-orphan",passive_deletes=True)

    def to_dict(self):
        return {
            'id':self.id,
            'author':self.user.username if self.user else 'unknown',
            'title':self.title,
            'content':self.content,
            'image_url':self.image_url,
            'likes':len(self.likes),
            'created_at':self.created_at.isoformat(),
            'updated_at':self.updated_at
        }



class Comments(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    content=db.Column(db.Text,nullable=False)
    user_id=db.Column(db.Integer,db.ForeignKey('users.id',ondelete='CASCADE'),nullable=False)
    post_id=db.Column(db.Integer,db.ForeignKey('posts.id',ondelete='CASCADE'),nullable=False)
    created_at=db.Column(db.DateTime,default=datetime.utcnow,nullable=False)

    post=db.relationship('Posts',back_populates='comments')
    user=db.relationship('Users',back_populates='comments')

    def to_dict(self):
        return {
            'id': self.id,
            'author': self.user.username,
            'content': self.content,
            'created_at': self.created_at.isoformat()
        }

class Likes(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey('users.id',ondelete='CASCADE'),nullable=False)
    post_id=db.Column(db.Integer,db.ForeignKey('posts.id',ondelete='CASCADE'),nullable=False)
    __table_args__=(db.UniqueConstraint('user_id','post_id',name='unique_like'),)
    
    post = db.relationship('Posts', back_populates='likes')
with app.app_context():
    db.create_all()


#--------------------------------------------------------------------------------------------------
@app.route('/')
def serve_frontend():
    return render_template('index.html')

@app.route('/signup',methods=['POST'])
def handle_signup():
    data=request.json
    hashp=generate_password_hash(data['password'])
    new_user=Users(username=data['username'],email=data['email'],password_hash=hashp)
    db.session.add(new_user)
    db.session.commit()
    return jsonify({'Success':'signup successful!'})

@app.route('/login',methods=['POST'])
def handle_login():
    data=request.json
    user=db.session.query(Users).filter(Users.username==data['username']).first()

    if not user or not check_password_hash(user.password_hash,data['password']):
        return jsonify({'error':'invalid credentials'})
    
    token=create_access_token(identity=str(user.id))

    return jsonify({
        'token': token,
        'username': user.username   # ✅ ADD THIS
    })
#___________________________________________________

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'],filename)


#_____________________________________________________
@app.route('/posts',methods=['POST'])
@jwt_required()
def add_post():
    user_id=int(get_jwt_identity())
    title=request.form.get('title')
    content=request.form.get('content')
    image=request.files.get('image')
    
    if not title or not content:
        return jsonify({'error':'title and content required'})
    
    image_url=None
    if image:
        filename=secure_filename(image.filename)
        image_path=os.path.join(app.config['UPLOAD_FOLDER'],filename)
        image.save(image_path)
        image_url=f"/uploads/{filename}"

    new_post=Posts(
        title=title,
        content=content,
        image_url=image_url,
        author_id=user_id
    )
    db.session.add(new_post)
    db.session.commit()
    print("FORM:", request.form)
    print("FILES:", request.files)
    print("IMAGE OBJECT:", request.files.get('image'))
    return jsonify({'success':'post created'})



@app.route('/posts',methods=['GET'])
@jwt_required()
def get_posts():
    user_id=int(get_jwt_identity())
    page=int(request.args.get('page',1))
    limit=int(request.args.get('limit',5))
    offset=(page-1)*limit
    posts=db.session.query(Posts).order_by(Posts.created_at.desc()).offset(offset).limit(limit).all()
    total_posts=db.session.query(Posts).count()
    return jsonify({
        'posts':[t.to_dict() for t in posts],
        'total':total_posts,
        'page':page,
        'pages':(total_posts+limit-1)//limit
    }
    )

@app.route('/posts/<int:id>',methods=['DELETE'])
@jwt_required()
def delete_posts(id):
    user_id=int(get_jwt_identity())
    post=db.session.query(Posts).filter(Posts.id==id,Posts.author_id==user_id).first()
    if not post:
        return jsonify({'error':'post does not exist'})
    db.session.delete(post)
    db.session.commit()
    return jsonify({'Success':'post deleted'})


@app.route('/posts/<int:id>', methods=['PUT'])
@jwt_required()
def update_posts(id):

    data = request.get_json()

    if not data:
        return jsonify({
            "error": "bad_request",
            "message": "update request cannot be empty"
        }), 400

    user_id = int(get_jwt_identity())
    post = db.session.query(Posts).filter(Posts.id == id).first()
    if not post:
        return jsonify({
            "error": "not_found",
            "message": "post does not exist"
        }), 404
    if post.author_id != user_id:
        return jsonify({
            "error": "forbidden",
            "message": "you cannot edit this post"
        }), 403

    if 'title' in data:
        post.title = data['title']

    if 'content' in data:
        post.content = data['content']

    post.updated_at = datetime.utcnow()
    db.session.commit()

    return jsonify({
        "success": True,
        "message": "changes successful"
    }), 200

@app.route('/posts/<int:id>/comments',methods=['POST'])
@jwt_required()
def add_comment(id):
    data=request.json
    user_id=int(get_jwt_identity())
    post=db.session.query(Posts).filter(Posts.id==id).first()
    if not post:
        return jsonify({'error':'Post doesnt exist'})

    new_comment=Comments(content=data['content'],user_id=user_id,post_id=id)
    db.session.add(new_comment)
    db.session.commit()

    return jsonify({'success':'comment creaated successfully'})

@app.route('/posts/<int:id>/comments',methods=['GET'])
def show_comments(id):
    page=int(request.args.get('page',1))
    limit=int(request.args.get('limit',5))
    offset=(page-1)*limit
    total_comments=db.session.query(Comments).filter(Comments.post_id==id).count()
    total_pages=(total_comments+limit-1)//limit


    post=db.session.query(Posts).filter(Posts.id==id).first()
    if not post:
        return jsonify({'error':'Post doesnt exist'})
    result=db.session.query(Comments).filter(Comments.post_id==id).order_by(Comments.created_at.desc()).offset(offset).limit(limit).all()

    return jsonify({
        'comments':[t.to_dict() for t in result],
        'page':page,
        'pages':total_pages,
        'total comments':total_comments

        })

@app.route('/comments/<int:id>',methods=['DELETE'])
@jwt_required()
def delete_comment(id):
    user_id=int(get_jwt_identity())
    comment=db.session.query(Comments).filter(Comments.user_id==user_id,Comments.id==id).first()
    if not comment:
        return jsonify({'error':'comment doesnt exist'})
    db.session.delete(comment)
    db.session.commit()
    return jsonify({'Success':'Comment deleted'})

@app.route('/comments/<int:id>',methods=['PUT'])
@jwt_required()
def update_comment(id):
    data=request.json
    user_id=int(get_jwt_identity())
    comment=db.session.query(Comments).filter(Comments.user_id==user_id,Comments.id==id).first()
    if not comment:
        return jsonify({'error':'comment doesnt exist'})
    if not data or 'content' not in data:
        return jsonify({'error': 'content required'}), 400
    if 'content' in data:
        comment.content=data['content']
    db.session.commit()
    return jsonify({'Success':'comment updated successfully'})

@app.route('/posts/<int:id>/likes',methods=['POST'])
@jwt_required()
def add_likes(id):
    user_id=int(get_jwt_identity())
    post=db.session.query(Posts).filter(Posts.id==id).first()
    if not post:
        return jsonify({'error':'post doesnt exist'})
    existing_like=db.session.query(Likes).filter(Likes.post_id==id,Likes.user_id==user_id).first()
    if existing_like:
        return jsonify({'error':'cannot add like,already liked by the current user'})
    new_like=Likes(user_id=user_id,post_id=id)
    db.session.add(new_like)
    db.session.commit()
    return jsonify({'success':'added a like'})

@app.route('/posts/<int:id>/unlike', methods=['DELETE'])
@jwt_required()
def unlike_post(id):
    user_id = int(get_jwt_identity())

    like = Likes.query.filter_by(user_id=user_id, post_id=id).first()
    if not like:
        return jsonify({'error': 'Like not found'}), 404

    db.session.delete(like)
    db.session.commit()

    return jsonify({'success': 'Post unliked'})
@app.route('/posts/search',methods=['GET'])
def search_posts():
    query=request.args.get('q','').strip()
    if not query:
        return jsonify({'Error':'you must enter something'})
    result=db.session.query(Posts).filter(Posts.title.ilike(f'%{query}%')|Posts.content.ilike(f'%{query}%')).order_by(Posts.created_at.desc()).all()
    return jsonify({
        'posts':[t.to_dict() for t in result],
        'total':len(result)

    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)