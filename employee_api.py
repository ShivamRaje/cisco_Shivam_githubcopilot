# create a flask rest api for employee management with add, list and delete endpoints
# use in memorylist and add basic validation and error handling
from flask import Flask, request, jsonify

app = Flask(__name__)

employees = []
current_id = 1

@app.route('/employees', methods=['GET'])
def list_employees():
    return jsonify(employees)
# generate code for adding an employee
@app.route('/employees', methods=['POST'])
def add_employee():
    global current_id
    data = request.get_json()
    if not data or 'name' not in data:
        return jsonify({'error': 'Invalid input'}), 400
    employee = {
        'id': current_id,
        'name': data['name'],
        'position': data.get('position', 'Unknown')
    }
    employees.append(employee)
    current_id += 1
    return jsonify({'message': 'Employee added', 'employee': employee}), 201

@app.route('/employees/<int:employee_id>', methods=['DELETE'])
def delete_employee(employee_id):
    global employees
    employees = [emp for emp in employees if emp['id'] != employee_id]
    return jsonify({'message': 'Employee deleted'})

if __name__ == '__main__':
    app.run(debug=True)