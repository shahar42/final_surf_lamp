#!/usr/bin/env python3
"""
Render MCP Server using FastMCP and curl
Provides access to Render service logs, deployments, and status with curl-based API calls.
"""

import os
import sys
import asyncio
import subprocess
import json
import logging
import re
from typing import Any, Dict, List, Optional
from datetime import datetime, timedelta, timezone

# MCP imports
from mcp.server.fastmcp import FastMCP
from deploy_tools import register_deployment_tools

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler(sys.stderr)]
)
logger = logging.getLogger("render-mcp")

# Initialize FastMCP server
mcp = FastMCP("render")

# Register deployment tools
register_deployment_tools(mcp)

# Configuration
RENDER_API_KEY = os.getenv("RENDER_API_KEY")
OWNER_ID = os.getenv("OWNER_ID")
RENDER_BASE_URL = "https://api.render.com"

# Service cache - will be populated on first use
SERVICES_CACHE = {}

if not RENDER_API_KEY:
    logger.error("ERROR: RENDER_API_KEY environment variable is required")
    sys.exit(1)
if not OWNER_ID:
    logger.error("ERROR: OWNER_ID environment variable is required for log access")
    sys.exit(1)

async def fetch_all_services() -> Dict[str, Dict[str, Any]]:
    """Fetch all services and cache them by name and ID"""
    global SERVICES_CACHE

    if SERVICES_CACHE:
        return SERVICES_CACHE

    try:
        url = f"{RENDER_BASE_URL}/v1/services?limit=100"
        response = await run_curl(url)

        services = {}
        for service in response:
            name = service.get('service', {}).get('name', '')
            service_id = service.get('service', {}).get('id', '')
            service_type = service.get('service', {}).get('type', '')

            if name and service_id:
                services[name] = {
                    'id': service_id,
                    'type': service_type,
                    'name': name,
                    'url': service.get('service', {}).get('serviceDetails', {}).get('url', '')
                }
                # Also index by ID for quick lookup
                services[service_id] = services[name]

        SERVICES_CACHE = services
        logger.info(f"Cached {len([s for s in services.values() if 'name' in s])} services")
        return services

    except Exception as e:
        logger.error(f"Failed to fetch services: {e}")
        return {}

async def get_service_id(service_name_or_id: Optional[str] = None) -> Optional[str]:
    """Get service ID by name or return the ID if already an ID"""
    if not service_name_or_id:
        # Return first web service as default
        services = await fetch_all_services()
        web_services = [s for s in services.values() if s.get('type') == 'web_service' and 'name' in s]
        if web_services:
            return web_services[0]['id']
        return None

    # If it's already a service ID, return it
    if service_name_or_id.startswith('srv-'):
        return service_name_or_id

    # Look up by name
    services = await fetch_all_services()
    service = services.get(service_name_or_id)
    if service:
        return service['id']

    return None

async def run_curl(url: str, method: str = "GET", data: Optional[Dict] = None) -> Dict[str, Any]:
    """Run curl command and return parsed JSON response"""

    cmd = ["curl", "-s", "-w", "%{http_code}"]

    # Add headers
    cmd.extend(["-H", f"Authorization: Bearer {RENDER_API_KEY}"])
    cmd.extend(["-H", "Content-Type: application/json"])
    cmd.extend(["-H", "User-Agent: Render-MCP-Server/1.0"])

    # Add method
    if method != "GET":
        cmd.extend(["-X", method])

    # Send JSON body on stdin, so values (e.g. secrets) never appear in `ps`
    body = json.dumps(data).encode() if data else None
    if body is not None:
        cmd.extend(["--data-binary", "@-"])

    cmd.append(url)

    try:
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=subprocess.PIPE if body is not None else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )
        stdout, stderr = await process.communicate(input=body)

        if process.returncode != 0:
            raise Exception(f"Curl failed: {stderr.decode()}")

        output = stdout.decode()

        # Split response body and status code
        if len(output) < 3:
            raise Exception("Invalid curl response")

        status_code = int(output[-3:])
        response_body = output[:-3]

        # Handle HTTP errors
        if status_code >= 400:
            raise Exception(f"HTTP {status_code}: {response_body}")

        # Parse JSON response
        if response_body.strip():
            return json.loads(response_body)
        else:
            return {}

    except Exception as e:
        raise Exception(f"API call failed: {str(e)}")




@mcp.tool()
async def render_deployments(service_id: Optional[str] = None, limit: int = 10) -> str:
    """
    Get recent deployment history for a Render service.

    Args:
        service_id: Service name or ID - use render_list_all_services() first if unknown. Defaults to first web service.
        limit: Number of recent deployments to show (max 50)

    Returns:
        Formatted deployment history (all timestamps in UTC - add 3 hours for Israel time)
    """
    try:
        target_service_id = await get_service_id(service_id)
        if not target_service_id:
            return "❌ No service found. Please specify a service name or ID."

        limit = min(limit, 50)

        url = f"{RENDER_BASE_URL}/v1/services/{target_service_id}/deploys?limit={limit}"
        response = await run_curl(url)

        # Debug: Add response structure info for troubleshooting
        if not isinstance(response, (list, dict)) or (isinstance(response, dict) and not response):
            return f"ERROR: Unexpected API response format for service {target_service_id}: {type(response)}"

        # Handle various API response formats
        if isinstance(response, list):
            deployments = response
        elif isinstance(response, dict):
            # Check for wrapped deployments
            deployments = response.get('deploys', response.get('data', []))
            # If still empty, check if each item has a 'deploy' wrapper
            if not deployments and response:
                deployments = [response]
        else:
            deployments = []

        if not deployments:
            return f"No deployments found for service {target_service_id}"

        # Format deployment history
        formatted = []
        formatted.append(f"Recent Deployments for Service: {target_service_id}")
        formatted.append(f"Showing {len(deployments)} most recent deployments")
        formatted.append("\n" + "="*80 + "\n")

        for i, deploy_item in enumerate(deployments, 1):
            # Handle deploy being wrapped in another structure
            if isinstance(deploy_item, dict) and 'deploy' in deploy_item:
                deploy = deploy_item['deploy']
            else:
                deploy = deploy_item

            # Safe extraction with type checking
            deploy_id = deploy.get('id', 'Unknown') if isinstance(deploy, dict) else 'Unknown'
            status = deploy.get('status', 'Unknown') if isinstance(deploy, dict) else 'Unknown'
            created_at = deploy.get('createdAt', 'Unknown') if isinstance(deploy, dict) else 'Unknown'
            finished_at = deploy.get('finishedAt', 'In Progress') if isinstance(deploy, dict) else 'In Progress'

            # Status mapping
            status_prefix = {
                'live': 'LIVE',
                'build_failed': 'FAILED',
                'build_in_progress': 'BUILDING',
                'canceled': 'CANCELED',
                'pre_deploy_failed': 'DEPLOY_FAILED',
                'created': 'CREATED',
                'build_successful': 'BUILD_OK',
                'deploy_started': 'DEPLOYING',
                'deploy_failed': 'DEPLOY_FAILED',
                'deploy_successful': 'DEPLOYED'
            }.get(status.lower() if status != 'Unknown' else 'unknown', 'UNKNOWN')

            formatted.append(f"[{i:02d}] {status_prefix} Deploy {deploy_id}")
            formatted.append(f"     Status: {status}")
            formatted.append(f"     Created: {created_at}")
            formatted.append(f"     Finished: {finished_at}")
            formatted.append("")

        return "\n".join(formatted)

    except Exception as e:
        return f"Error fetching deployments: {str(e)}"

@mcp.tool()
async def render_service_status(service_id: Optional[str] = None) -> str:
    """
    Get current service status and health information.

    Args:
        service_id: Service name or ID - use render_list_all_services() first if unknown

    Returns:
        Current service status and details (timestamps in UTC - add 3 hours for Israel time)
    """
    try:
        target_service_id = await get_service_id(service_id)
        if not target_service_id:
            return "❌ No service found. Please specify a service name or ID."

        url = f"{RENDER_BASE_URL}/v1/services/{target_service_id}"
        response = await run_curl(url)

        # Extract key information
        name = response.get('name', 'Unknown')
        service_type = response.get('type', 'Unknown')
        created_at = response.get('createdAt', 'Unknown')
        updated_at = response.get('updatedAt', 'Unknown')

        # Service type specific info
        service_details = response.get('serviceDetails', {})
        if service_type == 'web_service':
            url_info = service_details.get('url', 'No URL')
        else:
            url_info = 'N/A (Background Service)'

        formatted = []
        formatted.append(f"INFO: Service Status: {target_service_id}")
        formatted.append(f"SUCCESS: {name}")
        formatted.append("\n" + "="*50)
        formatted.append(f"Type: {service_type}")
        formatted.append(f"URL: {url_info}")
        formatted.append(f"Created: {created_at}")
        formatted.append(f"Last Updated: {updated_at}")

        # Add runtime info if available
        if service_details:
            if 'numInstances' in service_details:
                formatted.append(f"Instances: {service_details['numInstances']}")
            if 'plan' in service_details:
                formatted.append(f"Plan: {service_details['plan']}")

        return "\n".join(formatted)

    except Exception as e:
        return f"ERROR: Error fetching service status: {str(e)}"


@mcp.tool()
async def render_service_events(service_id: Optional[str] = None, limit: int = 20) -> str:
    """
    DEBUG: Intelligent service events analysis with actionable insights.

    ENHANCED FOR LLM USE: Provides structured, actionable insights instead of raw event data.
    Automatically categorizes issues, suggests solutions, and highlights what needs attention.

    Args:
        service_id: Render service ID (defaults to configured SERVICE_ID)
        limit: Number of recent events to analyze (max 50)

    Returns:
        Structured analysis with status summary, problems, and recommended actions
    """
    try:
        target_service_id = await get_service_id(service_id)
        if not target_service_id:
            return "❌ No service found. Please specify a service name or ID."
        limit = min(limit, 50)

        url = f"{RENDER_BASE_URL}/v1/services/{target_service_id}/events?limit={limit}"
        response = await run_curl(url)

        events = response if isinstance(response, list) else response.get('events', [])

        if not events:
            return f"LIST: No events found for service {target_service_id}\nTIP: This could indicate a new service or connection issues"

        # Analyze events for patterns
        deployments = []
        health_issues = []
        recent_problems = []

        for event_data in events:
            event = event_data.get('event', {})
            event_type = event.get('type', 'Unknown')
            timestamp = event.get('timestamp', 'Unknown')
            details = event.get('details', {})

            if 'deploy' in event_type:
                status = details.get('deployStatus', 'unknown')
                deployments.append({'type': event_type, 'status': status, 'time': timestamp})

            if 'unhealthy' in event_type or 'failed' in event_type.lower():
                recent_problems.append({'type': event_type, 'time': timestamp, 'details': details})

            if 'server_' in event_type:
                health_issues.append({'type': event_type, 'time': timestamp})

        # Generate intelligent summary
        formatted = []
        formatted.append(f"INTELLIGENT SERVICE ANALYSIS: {target_service_id}")
        formatted.append("=" * 60)

        # Overall Status Assessment
        recent_failures = len([p for p in recent_problems if any(keyword in p['type'].lower() for keyword in ['fail', 'error', 'unhealthy'])])
        if recent_failures == 0:
            formatted.append("STATUS: HEALTHY - No recent issues detected")
        elif recent_failures <= 2:
            formatted.append("STATUS: MINOR ISSUES - Some problems but service recovering")
        else:
            formatted.append("STATUS: NEEDS ATTENTION - Multiple recent failures")

        # Deployment Analysis
        if deployments:
            latest_deploy = deployments[0]
            deploy_status = latest_deploy.get('status', 'unknown')

            formatted.append(f"\nDEPLOYMENT STATUS:")
            if deploy_status == 'live':
                formatted.append("   Latest deployment: SUCCESSFUL")
            elif 'fail' in deploy_status:
                formatted.append("   Latest deployment: FAILED")
                formatted.append("   Action: Check build logs and fix deployment issues")
            else:
                formatted.append(f"   Latest deployment: {deploy_status.upper()}")

            total_deployments = len(deployments)
            failed_deployments = len([d for d in deployments if 'fail' in d.get('status', '')])
            if failed_deployments > 0:
                formatted.append(f"   Recent activity: {failed_deployments}/{total_deployments} deployments failed")

        # Health Analysis
        if health_issues:
            unhealthy_events = len([h for h in health_issues if 'unhealthy' in h['type']])
            healthy_events = len([h for h in health_issues if 'healthy' in h['type']])

            formatted.append(f"\nHEALTH MONITORING:")
            if unhealthy_events > healthy_events:
                formatted.append("   Stability concern: More unhealthy than healthy events")
                formatted.append("   Action: Monitor resource usage, consider scaling up")
            elif healthy_events > 0:
                formatted.append("   Recovery detected: Service self-healing properly")
            else:
                formatted.append("   Health status: No significant health events")

        # Problem Summary & Actions
        if recent_problems:
            formatted.append(f"\nRECENT PROBLEMS ({len(recent_problems)} found):")
            problem_types = {}
            for problem in recent_problems:
                ptype = problem['type']
                problem_types[ptype] = problem_types.get(ptype, 0) + 1

            for ptype, count in problem_types.items():
                formatted.append(f"   - {ptype}: {count} occurrences")

            formatted.append(f"\nRECOMMENDED ACTIONS:")
            if any('deploy' in p['type'] for p in recent_problems):
                formatted.append("   - Check deployment configuration and build process")
            if any('server' in p['type'] for p in recent_problems):
                formatted.append("   - Monitor server resources (CPU, memory, disk)")
                formatted.append("   - Consider upgrading service plan if resource-related")
            formatted.append("   - Review recent commits for potential code issues")

        else:
            formatted.append(f"\nNO PROBLEMS DETECTED")
            formatted.append("   Service appears to be running smoothly")

        # Quick Action Summary
        formatted.append(f"\nQUICK STATUS:")
        action_needed = recent_failures > 0 or len([d for d in deployments if 'fail' in d.get('status', '')]) > 0
        if action_needed:
            formatted.append("   ACTION REQUIRED: Issues need investigation")
        else:
            formatted.append("   NO ACTION NEEDED: Service operating normally")

        return "\n".join(formatted)

    except Exception as e:
        return f"ERROR: Error analyzing service events: {str(e)}"


@mcp.tool()
async def render_list_all_services() -> str:
    """
    List all services in the Render account.

    Returns:
        Formatted list of all services with basic info
    """
    try:
        url = f"{RENDER_BASE_URL}/v1/services"
        response = await run_curl(url)

        services = response if isinstance(response, list) else response.get('services', [])

        if not services:
            return "No services found in this Render account"

        # Format services list
        formatted = []
        formatted.append(f"SERVICES: All Render Services")
        formatted.append(f"INFO: Found {len(services)} services")
        formatted.append("\n" + "="*80 + "\n")

        for i, service_data in enumerate(services, 1):
            service = service_data.get('service', {})
            service_id = service.get('id', 'Unknown')
            name = service.get('name', 'Unknown')
            service_type = service.get('type', 'Unknown')
            created_at = service.get('createdAt', 'Unknown')

            # Service type emoji
            type_emoji = {
                'web_service': 'WEB:',
                'background_worker': 'WORKER:',
                'private_service': '🔒',
                'static_site': 'FILE:'
            }.get(service_type, 'LIST:')

            formatted.append(f"[{i:02d}] {type_emoji} {name}")
            formatted.append(f"     ID: {service_id}")
            formatted.append(f"     Type: {service_type}")
            formatted.append(f"     Created: {created_at}")

            # Add URL for web services
            service_details = service.get('serviceDetails', {})
            if service_type == 'web_service' and 'url' in service_details:
                formatted.append(f"     URL: {service_details['url']}")

            formatted.append("")

        return "\n".join(formatted)

    except Exception as e:
        return f"ERROR: Error listing services: {str(e)}"

@mcp.tool()
async def render_deploy_details(deploy_id: str, service_id: Optional[str] = None) -> str:
    """
    Get detailed information about a specific deployment.

    Args:
        deploy_id: The deployment ID to get details for
        service_id: Render service ID (defaults to configured SERVICE_ID)

    Returns:
        Detailed deployment information including commit details
    """
    try:
        target_service_id = await get_service_id(service_id)
        if not target_service_id:
            return "❌ No service found. Please specify a service name or ID."

        url = f"{RENDER_BASE_URL}/v1/services/{target_service_id}/deploys/{deploy_id}"
        response = await run_curl(url)

        deploy = response.get('deploy', response)

        if not deploy:
            return f"Deployment {deploy_id} not found"

        # Format deployment details
        formatted = []
        formatted.append(f"DEPLOY: Deployment Details: {deploy_id}")
        formatted.append("\n" + "="*60 + "\n")

        # Basic info
        formatted.append(f"Service ID: {target_service_id}")
        formatted.append(f"Status: {deploy.get('status', 'Unknown')}")
        formatted.append(f"Trigger: {deploy.get('trigger', 'Unknown')}")
        formatted.append(f"Created: {deploy.get('createdAt', 'Unknown')}")
        formatted.append(f"Started: {deploy.get('startedAt', 'Unknown')}")
        formatted.append(f"Finished: {deploy.get('finishedAt', 'In Progress')}")

        # Commit info
        commit = deploy.get('commit', {})
        if commit:
            formatted.append("\nNOTE: Commit Information:")
            formatted.append(f"Hash: {commit.get('id', 'Unknown')}")
            formatted.append(f"Message: {commit.get('message', 'No message')}")
            formatted.append(f"Created: {commit.get('createdAt', 'Unknown')}")

        return "\n".join(formatted)

    except Exception as e:
        return f"ERROR: Error fetching deployment details: {str(e)}"

# =================== NEW ENHANCED TOOLS ===================

# Core data fetcher for complex endpoints
async def _fetch_all_services_data() -> Dict[str, Any]:
    """Private function to fetch and parse all services data"""
    url = f"{RENDER_BASE_URL}/v1/services?limit=50"
    response = await run_curl(url)
    return response

def _parse_service_data(services_response):
    """Extract and structure key information from services"""
    parsed_services = []
    services_list = services_response if isinstance(services_response, list) else []

    for item in services_list:
        service = item.get('service', {})
        service_details = service.get('serviceDetails', {})
        plan = service_details.get('plan', 'unknown')

        # Calculate monthly cost
        cost = 0
        if plan == 'starter':
            cost = 7.0
        elif plan == 'standard':
            cost = 25.0
        elif plan == 'pro':
            cost = 85.0
        # free = $0

        parsed_services.append({
            'id': service.get('id'),
            'name': service.get('name'),
            'type': service.get('type'),
            'plan': plan,
            'cost': cost,
            'suspended': service.get('suspended'),
            'ssh_address': service_details.get('sshAddress'),
            'url': service_details.get('url'),
            'auto_deploy': service.get('autoDeploy'),
            'branch': service.get('branch'),
            'last_updated': service.get('updatedAt'),
            'region': service_details.get('region'),
            'num_instances': service_details.get('numInstances', 1),
            'build_command': service_details.get('envSpecificDetails', {}).get('buildCommand'),
            'start_command': service_details.get('envSpecificDetails', {}).get('startCommand')
        })
    return parsed_services

def _format_service_list(services, detailed=False):
    """Format services for display"""
    formatted = []
    for service in services:
        status_emoji = "SUCCESS:" if service['suspended'] == 'not_suspended' else "SUSPENDED:"
        type_emoji = {
            'web_service': 'WEB:',
            'background_worker': 'WORKER:',
            'private_service': '🔒',
            'static_site': 'FILE:'
        }.get(service['type'], 'LIST:')

        cost_str = f"${service['cost']:.0f}/mo" if service['cost'] > 0 else "FREE"

        line = f"{status_emoji} {type_emoji} {service['name']} ({service['plan']}, {cost_str})"

        if detailed:
            line += f"\n     ID: {service['id']}"
            if service['url']:
                line += f"\n     URL: {service['url']}"
            if service['ssh_address']:
                line += f"\n     SSH: {service['ssh_address']}"
            line += f"\n     Region: {service['region']}, Instances: {service['num_instances']}"
            line += f"\n     Auto-deploy: {service['auto_deploy']} (branch: {service['branch']})"

        formatted.append(line)

    return "\n".join(formatted)

@mcp.tool()
async def render_services_status(analysis_level: str = "summary") -> str:
    """
    SERVICES: Smart service status tool that adapts output based on your needs.

    USAGE GUIDANCE:
    - Use "summary" for quick health checks and cost overview
    - Use "detailed" for deep investigation and troubleshooting
    - Use "problems" to focus only on services needing attention

    Args:
        analysis_level: "summary" (default), "detailed", or "problems"

    Returns:
        Intelligent service analysis tailored to your investigation needs
    """
    try:
        data = await _fetch_all_services_data()
        services = _parse_service_data(data)

        if not services:
            return "No services found in this Render account"

        # Calculate summary stats
        total_services = len(services)
        active_services = len([s for s in services if s['suspended'] == 'not_suspended'])
        suspended_services = total_services - active_services
        total_cost = sum(s['cost'] for s in services)
        problem_services = [s for s in services if s['suspended'] != 'not_suspended' and s['cost'] > 0]

        if analysis_level == "problems":
            if not problem_services:
                return "ALL SERVICES HEALTHY\nNo issues detected - all services running normally"

            formatted = []
            formatted.append("SERVICES NEEDING ATTENTION")
            formatted.append("=" * 40)
            formatted.append(f"Problems Found: {len(problem_services)}")
            wasted_cost = sum(s['cost'] for s in problem_services)
            formatted.append(f"Money Being Wasted: ${wasted_cost:.2f}/month")
            formatted.append("\nACTION REQUIRED:")

            for service in problem_services:
                formatted.append(f"   {service['name']}: SUSPENDED but still billing ${service['cost']}/mo")
                formatted.append(f"      Recommended: Delete or resume this service")

            return "\n".join(formatted)

        elif analysis_level == "detailed":
            formatted = []
            formatted.append("DEBUG: DETAILED SERVICE ANALYSIS")
            formatted.append("═" * 60)
            formatted.append(f"INFO: Total: {total_services} | SUCCESS: Active: {active_services} | COST: Cost: ${total_cost:.2f}/mo")
            formatted.append("\n" + "─" * 60 + "\n")
            formatted.append(_format_service_list(services, detailed=True))

            if problem_services:
                formatted.append(f"\nWARNING: ATTENTION NEEDED: {len(problem_services)} services have issues")

            return "\n".join(formatted)

        else:  # summary (default)
            web_services = len([s for s in services if s['type'] == 'web_service'])
            workers = len([s for s in services if s['type'] == 'background_worker'])

            formatted = []
            formatted.append("SERVICES: SERVICES SUMMARY")
            formatted.append("═" * 30)
            formatted.append(f"INFO: Total: {total_services} | SUCCESS: Active: {active_services}")
            if suspended_services > 0:
                formatted.append(f"SUSPENDED: Suspended: {suspended_services}")
            formatted.append(f"COST: Monthly Cost: ${total_cost:.2f}")
            formatted.append(f"WEB: Web: {web_services} | WORKER: Workers: {workers}")

            if problem_services:
                formatted.append(f"ALERT: Issues: {len(problem_services)} services need attention")
                formatted.append("TIP: Use analysis_level='problems' for details")
            else:
                formatted.append("SUCCESS: All services healthy")

            formatted.append("\n" + "─" * 30)
            formatted.append(_format_service_list(services))

            return "\n".join(formatted)

    except Exception as e:
        return f"ERROR: Error fetching services status: {str(e)}"



# Service Management Tools
@mcp.tool()
async def render_restart_service(service_id: Optional[str] = None) -> str:
    """
    RESTART: Restart a Render service.

    Args:
        service_id: Service ID to restart (defaults to configured SERVICE_ID)

    Returns:
        Restart operation result
    """
    try:
        target_service_id = await get_service_id(service_id)
        if not target_service_id:
            return "❌ No service found. Please specify a service name or ID."

        url = f"{RENDER_BASE_URL}/v1/services/{target_service_id}/restart"
        response = await run_curl(url, method="POST")

        return f"SUCCESS: Service restart initiated for {target_service_id}\nRESTART: Service will restart momentarily"

    except Exception as e:
        return f"ERROR: Error restarting service: {str(e)}"

@mcp.tool()
async def render_suspend_service(service_id: Optional[str] = None) -> str:
    """
    SUSPENDED: Suspend a Render service (stops it from running).

    Args:
        service_id: Service ID to suspend (defaults to configured SERVICE_ID)

    Returns:
        Suspend operation result
    """
    try:
        target_service_id = await get_service_id(service_id)
        if not target_service_id:
            return "❌ No service found. Please specify a service name or ID."

        url = f"{RENDER_BASE_URL}/v1/services/{target_service_id}/suspend"
        response = await run_curl(url, method="POST")

        return f"SUSPENDED: Service suspension initiated for {target_service_id}\nCOST: Service will stop running and billing will pause"

    except Exception as e:
        return f"ERROR: Error suspending service: {str(e)}"

@mcp.tool()
async def render_resume_service(service_id: Optional[str] = None) -> str:
    """
    RESUME: Resume a suspended Render service.

    Args:
        service_id: Service ID to resume (defaults to configured SERVICE_ID)

    Returns:
        Resume operation result
    """
    try:
        target_service_id = await get_service_id(service_id)
        if not target_service_id:
            return "❌ No service found. Please specify a service name or ID."

        url = f"{RENDER_BASE_URL}/v1/services/{target_service_id}/resume"
        response = await run_curl(url, method="POST")

        return f"RESUME: Service resume initiated for {target_service_id}\nDEPLOY: Service will start up shortly (30-60 seconds)"

    except Exception as e:
        return f"ERROR: Error resuming service: {str(e)}"


@mcp.tool()
async def render_get_service_instances(service_id: Optional[str] = None) -> str:
    """
    INSTANCE: List running instances for a service.

    Args:
        service_id: Service ID to check (defaults to configured SERVICE_ID)

    Returns:
        List of service instances with creation times and status
    """
    try:
        target_service_id = await get_service_id(service_id)
        if not target_service_id:
            return "❌ No service found. Please specify a service name or ID."

        url = f"{RENDER_BASE_URL}/v1/services/{target_service_id}/instances"
        response = await run_curl(url)

        instances = response if isinstance(response, list) else []

        if not instances:
            return f"INSTANCE: No running instances found for service {target_service_id}"

        formatted = []
        formatted.append(f"INSTANCE: Service Instances for {target_service_id}")
        formatted.append("═" * 50)

        for i, instance in enumerate(instances, 1):
            instance_id = instance.get('id', 'Unknown')
            created_at = instance.get('createdAt', 'Unknown')
            formatted.append(f"[{i:02d}] {instance_id}")
            formatted.append(f"     Created: {created_at}")

        return "\n".join(formatted)

    except Exception as e:
        return f"ERROR: Error fetching service instances: {str(e)}"

# Environment and Resource Management
# (Most tools removed to reduce token usage - kept only essential ones)

@mcp.tool()
async def render_get_env_vars(service_id: Optional[str] = None, show_values: bool = False) -> str:
    """
    Get environment variables for a Render service.

    Args:
        service_id: Service name or ID (e.g., 'final-surf-lamp-web' or 'srv-xxx'). Defaults to first web service.
        show_values: If False (default), masks sensitive values. Set True to show actual values.

    Returns:
        List of environment variables with their keys and optionally values
    """
    try:
        target_service_id = await get_service_id(service_id)
        if not target_service_id:
            return "❌ No service found. Please specify a service name or ID."

        url = f"{RENDER_BASE_URL}/v1/services/{target_service_id}/env-vars"
        response = await run_curl(url)

        env_vars = response if isinstance(response, list) else []

        if not env_vars:
            return f"ENV VARS: No environment variables found for service {target_service_id}"

        formatted = []
        formatted.append(f"ENV VARS: Environment Variables for {target_service_id}")
        formatted.append("═" * 70)
        formatted.append("")

        # Sensitive keywords to mask
        sensitive_keywords = ['KEY', 'SECRET', 'PASSWORD', 'PASS', 'TOKEN', 'CREDENTIAL']

        for env_var_obj in env_vars:
            env_var = env_var_obj.get('envVar', {})
            key = env_var.get('key', 'Unknown')
            value = env_var.get('value', '')

            # Determine if this is sensitive
            is_sensitive = any(keyword in key.upper() for keyword in sensitive_keywords)

            has_url_credentials = re.search(r'://[^/@\s]+@', value or '') is not None

            if not show_values and has_url_credentials:
                display_value = re.sub(r'://([^:/@\s]+):[^@\s]*@', r'://\1:***@', value)[:50]
            elif show_values or not is_sensitive:
                # Show full value (or first 50 chars if too long)
                display_value = value[:50] + ('...' if len(value) > 50 else '')
            else:
                # Mask sensitive values
                display_value = '***'

            formatted.append(f"{key}: {display_value}")

        formatted.append("")
        formatted.append(f"Total: {len(env_vars)} environment variables")

        if not show_values:
            formatted.append("(Sensitive values masked. Use show_values=True to see actual values)")

        return "\n".join(formatted)

    except Exception as e:
        return f"ERROR: Error fetching environment variables: {str(e)}"

async def _env_var_exists(service_id: str, key: str) -> bool:
    response = await run_curl(f"{RENDER_BASE_URL}/v1/services/{service_id}/env-vars?limit=100")
    env_vars = response if isinstance(response, list) else []
    return any(item.get('envVar', {}).get('key') == key for item in env_vars)


@mcp.tool()
async def render_set_env_var(key: str, value: str, service_id: Optional[str] = None) -> str:
    """
    Add or update one environment variable on a Render service.

    Takes effect on the next deploy or restart; this tool does not redeploy.
    The value is never echoed back.

    Args:
        key: Variable name, e.g. 'FEATURE_FLAG'
        value: New value
        service_id: Service name or ID. Defaults to first web service.
    """
    try:
        target_service_id = await get_service_id(service_id)
        if not target_service_id:
            return "❌ No service found. Please specify a service name or ID."
        if not key or not key.strip():
            return "ERROR: key is required"

        existed = await _env_var_exists(target_service_id, key)
        url = f"{RENDER_BASE_URL}/v1/services/{target_service_id}/env-vars/{key}"
        await run_curl(url, method="PUT", data={"value": value})

        action = "Updated" if existed else "Added"
        return (f"SUCCESS: {action} {key} on {target_service_id}\n"
                f"NOTE: Redeploy or restart the service for it to take effect")
    except Exception as e:
        return f"ERROR: Error setting environment variable {key}: {str(e)}"


@mcp.tool()
async def render_delete_env_var(key: str, service_id: Optional[str] = None) -> str:
    """
    Delete one environment variable from a Render service.

    Irreversible: the value is gone unless you have it elsewhere.
    Takes effect on the next deploy or restart; this tool does not redeploy.

    Args:
        key: Variable name to delete
        service_id: Service name or ID. Defaults to first web service.
    """
    try:
        target_service_id = await get_service_id(service_id)
        if not target_service_id:
            return "❌ No service found. Please specify a service name or ID."

        if not await _env_var_exists(target_service_id, key):
            return f"ERROR: {key} is not set on {target_service_id}"

        url = f"{RENDER_BASE_URL}/v1/services/{target_service_id}/env-vars/{key}"
        await run_curl(url, method="DELETE")

        return (f"SUCCESS: Deleted {key} from {target_service_id}\n"
                f"NOTE: Redeploy or restart the service for it to take effect")
    except Exception as e:
        return f"ERROR: Error deleting environment variable {key}: {str(e)}"


@mcp.tool()
async def render_delete_service(service_id: str) -> str:
    """
    DELETE: Delete a Render service permanently.

    CAUTION: This action is irreversible and will permanently delete the service.

    Args:
        service_id: Service ID to delete (required for safety)

    Returns:
        Deletion operation result
    """
    try:
        if not service_id:
            return "ERROR: Service ID is required for deletion (safety measure)"

        # First get service info to confirm what we're deleting
        service_url = f"{RENDER_BASE_URL}/v1/services/{service_id}"
        service_response = await run_curl(service_url)
        service_name = service_response.get('name', 'Unknown')
        service_type = service_response.get('type', 'Unknown')

        # Perform deletion
        delete_url = f"{RENDER_BASE_URL}/v1/services/{service_id}"
        response = await run_curl(delete_url, method="DELETE")

        return f"DELETE: Service '{service_name}' ({service_type}) has been permanently deleted\nWARNING: Service ID: {service_id}\nTIP: This action cannot be undone"

    except Exception as e:
        if "404" in str(e):
            return f"ERROR: Service {service_id} not found - it may already be deleted"
        return f"ERROR: Error deleting service: {str(e)}"

@mcp.tool()
async def render_logs(
    service_id: Optional[str] = None,
    limit: int = 20,
    service_type: str = "web"
) -> str:
    """
    Get recent service runtime logs.

    Args:
        service_id: Service name or ID - use render_list_all_services() first if unknown
        limit: Number of recent log entries to show (max 100)
        service_type: Either 'web' or 'background' to choose default service type if no ID specified

    Returns:
        Formatted service logs with timestamps and log levels
    """
    try:
        # Determine target service ID
        if service_id:
            target_service_id = await get_service_id(service_id)
        else:
            # Auto-select based on service type
            services = await fetch_all_services()
            if service_type == "background":
                bg_services = [s for s in services.values() if s.get('type') == 'background_worker' and 'name' in s]
                target_service_id = bg_services[0]['id'] if bg_services else None
            else:
                web_services = [s for s in services.values() if s.get('type') == 'web_service' and 'name' in s]
                target_service_id = web_services[0]['id'] if web_services else None

        if not target_service_id:
            return f"❌ No {service_type} service found"

        limit = min(limit, 100)

        url = f"{RENDER_BASE_URL}/v1/logs?ownerId={OWNER_ID}&resource={target_service_id}&limit={limit}"
        response = await run_curl(url)

        logs = response.get('logs', [])
        if not logs:
            return f"No logs found for service {target_service_id}"

        # Format logs
        service_name = "Background Service" if service_type == 'background' else "Web Service"
        formatted = []
        formatted.append(f"LIST: {service_name} Logs: {target_service_id}")
        formatted.append(f"INFO: Showing {len(logs)} most recent entries")
        formatted.append("\n" + "="*80 + "\n")

        # Reverse to show oldest first (chronological order)
        for log in reversed(logs):
            timestamp = log.get('timestamp', '')
            message = log.get('message', '')
            level = 'info'

            # Extract level from labels
            for label in log.get('labels', []):
                if label.get('name') == 'level':
                    level = label.get('value', 'info')
                    break

            # Format timestamp
            try:
                dt = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
                time_str = dt.strftime('%H:%M:%S')
            except:
                time_str = timestamp[:8] if timestamp else "??:??:??"

            # Level emoji
            level_emoji = {
                'info': 'LOG:',
                'error': 'ERROR:',
                'warn': 'WARNING:',
                'warning': 'WARNING:',
                'debug': 'DEBUG:'
            }.get(level.lower(), 'NOTE:')

            formatted.append(f"{level_emoji} {time_str} | {message}")

        if response.get('hasMore'):
            formatted.append("\nLIST: More logs available (use higher --limit to get more)")

        return "\n".join(formatted)

    except Exception as e:
        return f"ERROR: Error fetching logs: {str(e)}"


@mcp.tool()
async def search_render_logs(
    search_term: str,
    service_id: Optional[str] = None,
    limit: int = 50,
    service_type: str = "web"
) -> str:
    """
    Search recent logs for specific text patterns.

    Args:
        search_term: Text to search for in log messages (case-insensitive)
        service_id: Render service ID (defaults to configured SERVICE_ID)
        limit: Number of recent log entries to search through (max 200)
        service_type: Either 'web' or 'background' to choose which service

    Returns:
        Filtered logs containing the search term
    """
    try:
        # Get logs using the existing tool
        all_logs = await render_logs(service_id=service_id, limit=limit, service_type=service_type)

        if all_logs.startswith("ERROR:"):
            return all_logs

        # Filter logs containing search term
        lines = all_logs.split('\n')
        header_lines = lines[:3]  # Keep the header
        log_lines = lines[4:]     # Skip header and separator

        search_lower = search_term.lower()
        matching_lines = [line for line in log_lines if search_lower in line.lower()]

        if not matching_lines:
            return f"DEBUG: No logs found containing '{search_term}'"

        # Reconstruct with new header
        formatted = []
        formatted.extend(header_lines[:2])  # Service name and count lines
        formatted[1] = f"DEBUG: Found {len(matching_lines)} entries matching '{search_term}'"
        formatted.append(lines[2])  # Separator line
        formatted.extend(matching_lines)

        return "\n".join(formatted)

    except Exception as e:
        return f"ERROR: Error searching logs: {str(e)}"


@mcp.tool()
async def render_recent_errors(
    service_id: Optional[str] = None,
    limit: int = 50,
    service_type: str = "web"
) -> str:
    """
    Get recent error and warning logs only.

    Args:
        service_id: Render service ID (defaults to configured SERVICE_ID)
        limit: Number of recent log entries to search through (max 200)
        service_type: Either 'web' or 'background' to choose which service

    Returns:
        Filtered logs showing only errors and warnings
    """
    try:
        # Get logs using the existing tool
        all_logs = await render_logs(service_id=service_id, limit=limit, service_type=service_type)

        if all_logs.startswith("ERROR:"):
            return all_logs

        # Filter for error/warning lines
        lines = all_logs.split('\n')
        header_lines = lines[:3]  # Keep the header
        log_lines = lines[4:]     # Skip header and separator

        error_lines = [line for line in log_lines if line.startswith(('ERROR:', 'WARNING:'))]

        if not error_lines:
            return f"SUCCESS: No recent errors or warnings found in last {limit} log entries"

        # Reconstruct with new header
        formatted = []
        formatted.extend(header_lines[:2])
        formatted[1] = f"WARNING: Found {len(error_lines)} errors/warnings in recent logs"
        formatted.append(lines[2])  # Separator line
        formatted.extend(error_lines)

        return "\n".join(formatted)

    except Exception as e:
        return f"ERROR: Error fetching recent errors: {str(e)}"

@mcp.tool()
async def check_active_arduinos(minutes: int = 20) -> str:
    """
    MONITORING: Check for actively polling Arduinos in the last N minutes by analyzing Render logs.
    
    Args:
        minutes: Time window in minutes (default 20)
        
    Returns:
        List of active Arduino IDs found in the logs.
    """
    try:
        # 1. Get Web Service ID
        services = await fetch_all_services()
        
        # Target the specific main web service
        target_service = next(
            (s for s in services.values() if s.get('name') == 'final-surf-lamp-web'),
            None
        )
        
        # Fallback to any web service if specific one not found
        if not target_service:
            web_services = [s for s in services.values() if s.get('type') == 'web_service']
            if not web_services:
                return "❌ No web service found."
            target_service = web_services[0]
            
        target_service_id = target_service['id']
        
        # 2. Fetch logs (limit 200)
        limit = 200
        url = f"{RENDER_BASE_URL}/v1/logs?ownerId={OWNER_ID}&resource={target_service_id}&limit={limit}"
        response = await run_curl(url)
        
        logs = response.get('logs', [])
        if not logs:
            return "No logs found."
            
        # 3. Parse logs
        active_devices = {}
        cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=minutes)
        
        # Regex for "GET /api/arduino/<ID>/data" and "GET /api/arduino/v2/<ID>/data"
        pattern = re.compile(r"GET /api/arduino/(?:v2/)?(\d+)/data")
        
        for log in logs:
            timestamp_str = log.get('timestamp')
            message = log.get('message', '')
            
            # Parse timestamp
            try:
                # 2025-12-15T00:10:28Z -> datetime
                dt = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
            except:
                continue
                
            if dt < cutoff_time:
                continue # Log is too old
                
            match = pattern.search(message)
            if match:
                arduino_id = match.group(1)
                # Store latest timestamp for this ID
                if arduino_id not in active_devices:
                    active_devices[arduino_id] = dt
                elif dt > active_devices[arduino_id]:
                    active_devices[arduino_id] = dt
                    
        # 4. Format output
        current_time = datetime.now(timezone.utc)
        if not active_devices:
            return f"No active Arduinos found in logs from the last {minutes} minutes (checked at {current_time.strftime('%H:%M:%S')} UTC)."
            
        result = [f"Found {len(active_devices)} active Arduinos (checked at {current_time.strftime('%H:%M:%S')} UTC):"]
        result.append(f"| {'ID':<5} | {'Last Seen (UTC)':<15} | {'Ago':<10} |")
        result.append(f"|{'-'*7}|{'-'*17}|{'-'*12}|")
        
        for aid, last_seen in sorted(active_devices.items(), key=lambda x: int(x[0])):
            diff = current_time - last_seen
            total_seconds = int(diff.total_seconds())
            
            if total_seconds < 0:
                ago = f"in {-total_seconds}s" # Future timestamp handling
            elif total_seconds < 60:
                ago = f"{total_seconds}s"
            else:
                ago = f"{total_seconds // 60}m {total_seconds % 60}s"
                
            result.append(f"| {aid:<5} | {last_seen.strftime('%H:%M:%S'):<15} | {ago:<10} |")
            
        return "\n".join(result)

    except Exception as e:
        return f"ERROR: {str(e)}"

@mcp.tool()
async def render_latest_deployment_logs(
    service_id: Optional[str] = None,
    lines: int = 50
) -> str:
    """
    Get logs from the most recent deployment for debugging deployment issues.

    Args:
        service_id: Render service ID (defaults to configured SERVICE_ID)
        lines: Number of recent log lines to show from latest deployment

    Returns:
        Recent logs that may help debug deployment issues
    """
    try:
        target_service_id = await get_service_id(service_id)
        if not target_service_id:
            return "❌ No service found. Please specify a service name or ID."

        # Get recent deployments to find the latest one
        deployments_result = await render_deployments(service_id=target_service_id, limit=1)

        if deployments_result.startswith("ERROR:"):
            return deployments_result

        # Get recent logs (more than requested to account for non-deployment logs)
        logs_result = await render_logs(service_id=target_service_id, limit=lines * 2)

        if logs_result.startswith("ERROR:"):
            return logs_result

        # Format for deployment context
        formatted = []
        formatted.append(f"DEPLOY: Latest Deployment Logs: {target_service_id}")
        formatted.append(f"INFO: Showing recent {lines} deployment-related entries")
        formatted.append("\n" + "="*80 + "\n")

        # Extract log lines and take the most recent ones
        lines_list = logs_result.split('\n')[4:]  # Skip header
        recent_lines = [line for line in lines_list if line.strip()][-lines:]

        formatted.extend(recent_lines)

        return "\n".join(formatted)

    except Exception as e:
        return f"ERROR: Error fetching deployment logs: {str(e)}"


@mcp.tool()
async def render_read_error_reports(limit: int = 10) -> str:
    """
    ERROR REPORTS: Read user-submitted error reports from the Surf Lamp web service.

    Users can submit error reports via the dashboard's "Report Error" button. This tool
    fetches those reports from the production web service.

    Args:
        limit: Number of recent reports to show (default: 10, max: 100)

    Returns:
        Formatted error reports with user details, timestamps, and descriptions
    """
    try:
        # Validate limit
        limit = min(max(1, limit), 100)

        # URL to the API endpoint on the web service (unauthenticated)
        reports_url = "https://final-surf-lamp-web.onrender.com/api/error-reports"

        # Use curl to fetch the reports
        cmd = ["curl", "-s", "-w", "%{http_code}", "-L", reports_url]

        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )
        stdout, stderr = await process.communicate()

        if process.returncode != 0:
            return f"ERROR: Curl failed: {stderr.decode()}"

        output = stdout.decode()

        # Split response body and status code
        if len(output) < 3:
            return "ERROR: Invalid response from web service"

        status_code = int(output[-3:])
        response_body = output[:-3]

        if status_code >= 400:
            return f"ERROR: HTTP {status_code} from web service"

        # Check if response is empty
        if not response_body.strip():
            return "INFO: No error reports found (empty response)"

        # Parse JSON response
        try:
            data = json.loads(response_body)
            reports = data.get('reports', [])
        except json.JSONDecodeError as e:
            return f"ERROR: Invalid JSON response: {e}"

        if not reports:
            return "INFO: No error reports found"

        # Apply limit (get most recent N reports)
        recent_reports = reports[-limit:] if len(reports) > limit else reports

        # Format output for Claude
        formatted = []
        formatted.append(f"ERROR REPORTS: User-Submitted Error Reports from Surf Lamp")
        formatted.append(f"INFO: Showing {len(recent_reports)} of {len(reports)} total reports")
        formatted.append("")
        formatted.append("=" * 80)
        formatted.append("")

        # Show most recent first
        for i, report in enumerate(reversed(recent_reports), 1):
            timestamp = report.get('timestamp', 'Unknown')
            username = report.get('username', 'Unknown')
            user_id = report.get('user_id', 'N/A')
            email = report.get('email', 'Unknown')
            location = report.get('location', 'Unknown')
            lamp_id = report.get('lamp_id', 'N/A')
            arduino_id = report.get('arduino_id', 'N/A')
            description = report.get('error_description', 'No description')
            user_agent = report.get('user_agent', 'Unknown')

            formatted.append(f"[{i:02d}] REPORT")
            formatted.append(f"     Timestamp: {timestamp}")
            formatted.append(f"     User: {username} (ID: {user_id})")
            formatted.append(f"     Email: {email}")
            formatted.append(f"     Location: {location}")
            formatted.append(f"     Lamp ID: {lamp_id} | Arduino ID: {arduino_id}")
            formatted.append(f"     User Agent: {user_agent}")
            formatted.append(f"     Description: {description}")
            formatted.append("")

        return "\n".join(formatted)

    except Exception as e:
        return f"ERROR: Failed to read error reports: {str(e)}"


# Test API connection on startup
async def test_connection():
    """Test Render API connection on startup"""
    try:
        await render_service_status()
        logger.info("SUCCESS: Render API connection successful")
        return True
    except Exception as e:
        logger.error(f"ERROR: Render API connection failed: {e}")
        return False

logger.info("Render MCP Server initialized with FastMCP")

if __name__ == "__main__":
    # Test API connection
    asyncio.run(test_connection())

    # Run the FastMCP server
    logger.info("Starting Render MCP Server for Claude Code...")
    logger.info("MCP Server ready for Claude Code with FastMCP integration")
    mcp.run(transport='stdio')