from flask import Flask, render_template, request, redirect, url_for, session, flash
import boto3
import uuid
import random
from datetime import datetime
from botocore.exceptions import NoCredentialsError, PartialCredentialsError

app = Flask(__name__)
app.secret_key = "bloodsync_secret_key"

# ---------- AWS CONFIG WITH FALLBACK ----------
# Try to initialize AWS DynamoDB, fall back to mock data if credentials unavailable
aws_available = False
users_table = None
donors_table = None
requests_table = None
inventory_table = None

# Mock data storage (used when AWS is unavailable)
mock_users = {}
mock_donors = {}
mock_requests = {}
mock_inventory = {
    'A+': {'units': 50},
    'A-': {'units': 30},
    'B+': {'units': 45},
    'B-': {'units': 25},
    'AB+': {'units': 20},
    'AB-': {'units': 15},
    'O+': {'units': 60},
    'O-': {'units': 40}
}

try:
    dynamodb = boto3.resource(
        'dynamodb',
        region_name='ap-south-1'  # change if needed
    )
    
    users_table = dynamodb.Table('BloodSync_Users')
    donors_table = dynamodb.Table('BloodSync_Donors')
    requests_table = dynamodb.Table('BloodSync_Requests')
    inventory_table = dynamodb.Table('BloodSync_Inventory')
    
    # Test connection by trying to describe the table
    users_table.load()
    aws_available = True
    print("✓ AWS DynamoDB connected successfully")
except (NoCredentialsError, PartialCredentialsError, Exception) as e:
    print(f"⚠ AWS DynamoDB unavailable: {str(e)}")
    print("✓ Using mock data storage instead")
    aws_available = False

# ---------- HELPERS ----------
def generate_6_digit_id():
    return str(random.randint(100000, 999999))

def safe_scan_table(table_name, mock_data):
    """Safely scan a table with fallback to mock data"""
    if aws_available and table_name == 'users':
        try:
            return users_table.scan()
        except Exception as e:
            print(f"Error scanning {table_name}: {e}")
            return {'Items': list(mock_data.values())}
    elif aws_available and table_name == 'donors':
        try:
            return donors_table.scan()
        except Exception as e:
            print(f"Error scanning {table_name}: {e}")
            return {'Items': list(mock_data.values())}
    elif aws_available and table_name == 'requests':
        try:
            return requests_table.scan()
        except Exception as e:
            print(f"Error scanning {table_name}: {e}")
            return {'Items': list(mock_data.values())}
    elif aws_available and table_name == 'inventory':
        try:
            return inventory_table.scan()
        except Exception as e:
            print(f"Error scanning {table_name}: {e}")
            return {'Items': list(mock_data.values())}
    else:
        return {'Items': list(mock_data.values())}

def safe_put_item(table_name, item):
    """Safely put an item with fallback to mock data"""
    if aws_available and table_name == 'users':
        try:
            return users_table.put_item(Item=item)
        except Exception as e:
            print(f"Error putting item to {table_name}: {e}")
            mock_users[item.get('user_id')] = item
    elif aws_available and table_name == 'donors':
        try:
            return donors_table.put_item(Item=item)
        except Exception as e:
            print(f"Error putting item to {table_name}: {e}")
            mock_donors[item.get('donor_id')] = item
    elif aws_available and table_name == 'requests':
        try:
            return requests_table.put_item(Item=item)
        except Exception as e:
            print(f"Error putting item to {table_name}: {e}")
            mock_requests[item.get('request_id')] = item
    elif aws_available and table_name == 'inventory':
        try:
            return inventory_table.put_item(Item=item)
        except Exception as e:
            print(f"Error putting item to {table_name}: {e}")
            mock_inventory[item.get('blood_group')] = item
    else:
        if table_name == 'users':
            mock_users[item.get('user_id')] = item
        elif table_name == 'donors':
            mock_donors[item.get('donor_id')] = item
        elif table_name == 'requests':
            mock_requests[item.get('request_id')] = item
        elif table_name == 'inventory':
            mock_inventory[item.get('blood_group')] = item

# ---------- ROUTES ----------
@app.route('/')
def home():
    # Calculate statistics using safe functions
    donors_response = safe_scan_table('donors', mock_donors)
    requests_response = safe_scan_table('requests', mock_requests)
    inventory_response = safe_scan_table('inventory', mock_inventory)
    
    total_donors = len(donors_response.get('Items', []))
    total_requests = len(requests_response.get('Items', []))
    fulfilled_requests = len([r for r in requests_response.get('Items', []) if r.get('status') == 'Fulfilled'])
    
    # Calculate total units from inventory
    total_units = sum([item.get('units', 0) for item in inventory_response.get('Items', [])])
    
    # Build inventory dict for display
    inventory_dict = {}
    for item in inventory_response.get('Items', []):
        blood_group = item.get('blood_group', 'Unknown')
        inventory_dict[blood_group] = item.get('units', 0)
    
    # Ensure all blood groups are in the dict
    for bg in ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-']:
        if bg not in inventory_dict:
            inventory_dict[bg] = 0
    
    stats = {
        'total_donors': total_donors,
        'total_requests': total_requests,
        'fulfilled_requests': fulfilled_requests,
        'total_units': total_units,
        'inventory': inventory_dict
    }
    
    return render_template('index.html', stats=stats)

# ---------- AUTH ----------
@app.route('/register', methods=['POST'])
def register():
    user_id = generate_6_digit_id()

    item = {
        'user_id': user_id,
        'name': request.form.get('name'),
        'email': request.form.get('email'),
        'password': request.form.get('password'),
        'role': request.form.get('role'),  # donor / requestor / admin
        'created_at': str(datetime.now())
    }
    
    safe_put_item('users', item)

    flash("Registration successful")
    return redirect(url_for('home'))

@app.route('/login', methods=['POST'])
def login():
    email = request.form.get('email')
    password = request.form.get('password')

    response = safe_scan_table('users', mock_users)
    for user in response['Items']:
        if user.get('email') == email and user.get('password') == password:
            session['user'] = user
            return redirect(url_for(f"{user.get('role')}_dashboard"))

    flash("Invalid credentials")
    return redirect(url_for('home'))

# ---------- DONOR ----------
@app.route('/donor/dashboard')
def donor_dashboard():
    return render_template('donor_dashboard.html')

@app.route('/donor/register', methods=['GET', 'POST'])
def donor_register():
    if request.method == 'GET':
        return render_template('donor_register.html')
    
    donor_id = generate_6_digit_id()

    item = {
        'donor_id': donor_id,
        'user_id': session.get('user', {}).get('user_id'),
        'blood_group': request.form.get('blood_group'),
        'health_condition': request.form.get('health_condition'),
        'last_donated': request.form.get('last_donated')
    }
    
    safe_put_item('donors', item)

    flash("Donor registered successfully")
    return redirect(url_for('donor_dashboard'))

@app.route('/donor/login', methods=['GET', 'POST'])
def donor_login():
    if request.method == 'GET':
        return render_template('donor_login.html')
    
    email = request.form.get('email')
    password = request.form.get('password')

    response = safe_scan_table('users', mock_users)
    for user in response['Items']:
        if user.get('email') == email and user.get('password') == password and user.get('role') == 'donor':
            session['user'] = user
            return redirect(url_for('donor_dashboard'))

    flash("Invalid credentials")
    return redirect(url_for('donor_login'))

# ---------- REQUESTOR ----------
@app.route('/requestor/dashboard')
def requestor_dashboard():
    inventory_response = safe_scan_table('inventory', mock_inventory)
    inventory = inventory_response.get('Items', [])
    return render_template('requestor_dashboard.html', inventory=inventory)

@app.route('/request/blood', methods=['GET', 'POST'])
def request_blood():
    if request.method == 'GET':
        return render_template('request_blood.html')
    
    request_id = generate_6_digit_id()

    item = {
        'request_id': request_id,
        'user_id': session.get('user', {}).get('user_id'),
        'blood_group': request.form.get('blood_group'),
        'units': int(request.form.get('units', 0)),
        'status': 'Pending',
        'requested_at': str(datetime.now())
    }
    
    safe_put_item('requests', item)

    flash("Blood request submitted")
    return redirect(url_for('requestor_dashboard'))

@app.route('/requestor/register', methods=['GET', 'POST'])
def requestor_register():
    if request.method == 'GET':
        return render_template('requestor_register.html')
    
    user_id = generate_6_digit_id()

    item = {
        'user_id': user_id,
        'name': request.form.get('name'),
        'email': request.form.get('email'),
        'password': request.form.get('password'),
        'role': 'requestor',
        'created_at': str(datetime.now())
    }
    
    safe_put_item('users', item)

    flash("Registration successful")
    return redirect(url_for('requestor_login'))

@app.route('/requestor/login', methods=['GET', 'POST'])
def requestor_login():
    if request.method == 'GET':
        return render_template('requestor_login.html')
    
    email = request.form.get('email')
    password = request.form.get('password')

    response = safe_scan_table('users', mock_users)
    for user in response['Items']:
        if user.get('email') == email and user.get('password') == password and user.get('role') == 'requestor':
            session['user'] = user
            return redirect(url_for('requestor_dashboard'))

    flash("Invalid credentials")
    return redirect(url_for('requestor_login'))

@app.route('/search/donors', methods=['GET', 'POST'])
def search_donors():
    donors = []
    if request.method == 'POST':
        blood_group = request.form.get('blood_group')
        response = safe_scan_table('donors', mock_donors)
        donors = [d for d in response['Items'] if d.get('blood_group') == blood_group]
    
    return render_template('search_donors.html', donors=donors)

@app.route('/inventory/view')
def blood_inventory_view():
    inventory_response = safe_scan_table('inventory', mock_inventory)
    inventory = inventory_response.get('Items', [])
    return render_template('blood_inventory.html', inventory=inventory)

@app.route('/about')
def about():
    return render_template('about.html')

# ---------- ADMIN ----------
@app.route('/admin/dashboard')
def admin_dashboard():
    donors_response = safe_scan_table('donors', mock_donors)
    requests_response = safe_scan_table('requests', mock_requests)
    inventory_response = safe_scan_table('inventory', mock_inventory)
    
    donors = donors_response.get('Items', [])
    requests_data = requests_response.get('Items', [])
    inventory = inventory_response.get('Items', [])

    return render_template(
        'admin_dashboard.html',
        donors=donors,
        requests=requests_data,
        inventory=inventory
    )

@app.route('/inventory/update', methods=['POST'])
def update_inventory():
    blood_group = request.form.get('blood_group')
    units = int(request.form.get('units', 0))
    
    item = {
        'blood_group': blood_group,
        'units': units
    }
    
    safe_put_item('inventory', item)
    
    flash("Inventory updated")
    return redirect(url_for('admin_dashboard'))

# ---------- LOGOUT ----------
@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('home'))

# ---------- RUN ----------
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
