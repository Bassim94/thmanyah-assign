# Only this PC's internet address may send to MediaLive.
data "http" "my_address" {
  url = "https://checkip.amazonaws.com"
}

resource "aws_medialive_input_security_group" "this_pc" {
  whitelist_rules {
    cidr = "${chomp(data.http.my_address.response_body)}/32"
  }
}

# The door where the encrypted stream arrives (SRT).
# Terraform's own MediaLive input has no SRT settings yet, so CloudFormation makes it.
resource "aws_cloudformation_stack" "input" {
  name = "thmanyah-broadcast-input"

  template_body = jsonencode({
    Resources = {
      Input = {
        Type = "AWS::MediaLive::Input"
        Properties = {
          Name                = "thmanyah-broadcast"
          Type                = "SRT_LISTENER"
          InputSecurityGroups = [aws_medialive_input_security_group.this_pc.id]
          SrtSettings = {
            SrtListenerSettings = {
              MinimumLatency = 1000 # The encoder asks for 4 seconds, and the longer time is used.
              Decryption = {
                Algorithm           = "AES256"
                PassphraseSecretArn = aws_secretsmanager_secret.passphrase.arn
              }
            }
          }
        }
      }
    }
    Outputs = {
      InputId = { Value = { Ref = "Input" } }
    }
  })

  depends_on = [aws_secretsmanager_secret_version.passphrase]
}