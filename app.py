# create a simple flask based todo api with add, list and delete endpoints
from flask import Flask, request, jsonify
app = Flask(__name__)
todos = []
current_id = 1
@app.route('/todos', methods=['GET'])
def list_todos():
    return jsonify(todos)
# generate code for adding a todo item
@app.route('/todos', methods=['POST'])
def add_todo():
    global current_id
   # previous code is not working properly give me sother code
    data = request.get_json()
   # give the code to accept into the todo object with id, title and status
    todo_item = {
        'id': current_id,
        'title': data.get('title'),
        'status': data.get('completed', 'pending')
    }
    todos.append(todo_item)
    current_id += 1
    return jsonify({'message': 'Todo added', 'todo': todo_item}), 201
   
@app.route('/todos/<int:todo_id>', methods=['DELETE'])
def delete_todo(todo_id):
    global todos
    if 0 <= todo_id < len(todos):
        removed_todo = todos.pop(todo_id)
        return jsonify({'message': 'Todo deleted', 'todo': removed_todo})
    else:
        return jsonify({'message': 'Todo not found'}), 404
    
if __name__ == '__main__':
    app.run(debug=True)