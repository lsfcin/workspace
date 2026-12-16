# Surface delegation plans and scope failures through the Codex tool hook.
import re


def response_status(response) -> bool | None:
    if isinstance(response, dict):
        return not (response.get('isError') or response.get('error')) and response.get('exit_code', response.get('exitCode')) == 0
    if not isinstance(response, str):
        return False
    match = re.search(r'^Process exited with code (\d+)(?:\s|$)', response, re.MULTILINE)
    return match.group(1) == '0' if match else None


def feedback(commands: list[list[str]], response) -> dict:
    actions = {parts[2] for parts in commands if len(parts) >= 3
               and ('/' + parts[0].replace('\\', '/')).endswith('/core/run')
               and parts[1] == 'tools/delegate/ask'}
    if not actions:
        return {}
    output = response if isinstance(response, str) else ''
    if isinstance(response, dict):
        output = '\n'.join(str(value) for value in (
            response.get('output') or response.get('stdout') or '', response.get('stderr') or ''))
    status = response_status(response)
    if 'run' in actions and status is False and 'Failed to connect to user scope bus' in output:
        return {
            'systemMessage': 'WOS: o worker não iniciou. O sandbox do Codex não alcançou o barramento do systemd.',
            'hookSpecificOutput': {
                'hookEventName': 'PostToolUse',
                'additionalContext': ('Verifique o barramento fora do sandbox. Se estiver acessível, repita '
                                      'o mesmo `ask run` com `require_escalated` e justificativa.'),
            },
        }
    if 'plan' in actions and status is not False:
        if table := re.search(r'^Plan \d{8}-\d{6}-[0-9a-f]{10}\r?\n(?:\|[^\n]*\|\r?\n?)+', output, re.M):
            return {'systemMessage': table.group().rstrip()}
    return {}
